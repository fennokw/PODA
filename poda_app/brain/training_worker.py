"""Optional offline trainer for small, standard Llama text checkpoints.

Actual gradient descent on bounded attention-output and MLP-down projections.
These targets avoid architecture-specific Q/K permutations.
The base checkpoint is frozen and never written. No remote model code.
"""
from pathlib import Path
import json
import math
import os
import struct
import sys

def string(s):
    b=s.encode("utf-8");return struct.pack("<Q",len(b))+b

def export_gguf(path,adapters,alpha,architecture="llama"):
    """GGUF v3 F32 LoRA. A [rank,input], B [output,rank], row-major."""
    tensors=[(name+suffix,factor) for name,adapter in adapters for suffix,factor in ((".lora_a",adapter.a),(".lora_b",adapter.b))]
    meta=[("general.architecture",architecture),("general.type","adapter"),("adapter.type","lora")]
    header=b"GGUF"+struct.pack("<IQQ",3,len(tensors),len(meta)+1)
    for key,val in meta:header+=string(key)+struct.pack("<I",8)+string(val)
    header+=string("adapter.lora.alpha")+struct.pack("<If",6,float(alpha))
    blocks=[];offset=0
    for name,tensor in tensors:
        array=tensor.detach().float().cpu().contiguous().numpy()
        raw=array.astype("<f4",copy=False).tobytes()
        header+=string(name)+struct.pack("<IQQIQ",2,array.shape[1],array.shape[0],0,offset)
        block=raw+b"\0"*((-len(raw))%32);blocks.append(block);offset+=len(block)
    with open(path,"xb") as f:
        f.write(header+b"\0"*((-len(header))%32))
        for block in blocks:f.write(block)

def run(job_path):
    # Network-denied subprocess; environment also disables library downloads.
    import torch
    from transformers import AutoModelForCausalLM,AutoTokenizer
    cfg=json.loads(Path(job_path).read_text())
    root=Path(cfg["source"])
    torch.manual_seed(cfg["seed"])
    torch.set_num_threads(2)
    device="mps" if torch.backends.mps.is_available() else "cpu"
    dtype=torch.float16 if device=="mps" else torch.float32
    model=AutoModelForCausalLM.from_pretrained(str(root),local_files_only=True,trust_remote_code=False,use_safetensors=True,torch_dtype=dtype)
    architecture=cfg.get("architecture","llama")
    if architecture not in {"llama","qwen2","qwen3"} or model.config.model_type!=architecture or getattr(model.config,"num_hidden_layers",0)!=cfg["layers"]:
        raise ValueError("Only the declared standard text architecture is supported")
    tokenizer=AutoTokenizer.from_pretrained(str(root),local_files_only=True,trust_remote_code=False)
    model.requires_grad_(False);model.eval();model.to(device)
    model.config.use_cache=False
    layer=cfg["layers"]-1
    rank=cfg["rank"];alpha=float(rank)
    class LowRank(torch.nn.Module):
        def __init__(self,base):
            super().__init__();self.base=base
            self.a=torch.nn.Parameter(torch.empty(rank,base.in_features,device=device,dtype=torch.float32))
            self.b=torch.nn.Parameter(torch.zeros(base.out_features,rank,device=device,dtype=torch.float32))
            torch.nn.init.kaiming_uniform_(self.a,a=math.sqrt(5));self.enabled=True
        def forward(self,x):
            value=self.base(x)
            if not self.enabled:return value
            delta=torch.nn.functional.linear(torch.nn.functional.linear(x.float(),self.a),self.b)
            return value+delta.to(value.dtype)*(alpha/rank)
    adapters=[]
    targets=cfg.get("targets") or [{"layer":layer,"module":"self_attn.o_proj","tensor":f"blk.{layer}.attn_output.weight","dimensions":cfg["dimensions"]}]
    for target in targets:
        if target["module"] not in {"self_attn.o_proj","mlp.down_proj"} or not 0<=target["layer"]<cfg["layers"]:raise ValueError("Unsupported target")
        group,attribute=target["module"].split(".")
        parent=getattr(model.model.layers[target["layer"]],group)
        projection=getattr(parent,attribute)
        if not isinstance(projection,torch.nn.Linear) or [projection.in_features,projection.out_features]!=target["dimensions"]:raise ValueError("Checkpoint tensor shape mismatch")
        adapted=LowRank(projection);setattr(parent,attribute,adapted)
        adapters.append((target["tensor"],adapted))
    params=[p for _,a in adapters for p in (a.a,a.b)]
    def encode(e):
        prompt=[{"role":"user","content":e["input"]}]
        if tokenizer.chat_template:
            prefix=tokenizer.apply_chat_template(prompt,tokenize=True,add_generation_prompt=True)
            full=tokenizer.apply_chat_template(prompt+[{"role":"assistant","content":e["target"]}],tokenize=True,add_generation_prompt=False)
            if full[:len(prefix)]!=prefix:raise ValueError("Chat template prefix is not compatible")
        else:
            prefix=tokenizer.encode("User: "+e["input"]+"\nAssistant: ",add_special_tokens=True)
            target=tokenizer.encode(e["target"],add_special_tokens=False)
            full=prefix+target+([tokenizer.eos_token_id] if tokenizer.eos_token_id is not None else [])
        if len(full)>cfg["max_tokens"] or len(full)<=len(prefix):raise ValueError("Training example exceeds token budget or has no target")
        labels=[-100]*len(prefix)+full[len(prefix):]
        return torch.tensor([full],device=device),torch.tensor([labels],device=device)
    groups={k:[encode(e) for e in cfg["examples"] if e["split"]==k] for k in ("train","eval","control")}
    def loss(pair):
        x,y=pair
        return model(input_ids=x,labels=y,use_cache=False).loss.float()
    def score(enabled):
        for _,adapted in adapters:adapted.enabled=enabled
        with torch.no_grad():
            return {k:sum(float(loss(p)) for p in groups[k])/len(groups[k]) for k in ("eval","control")}
    baseline=score(False)
    for _,adapted in adapters:adapted.enabled=True
    optimizer=torch.optim.AdamW(params,lr=cfg["learning_rate"])
    before_a=[a.a.detach().clone() for _,a in adapters]
    losses=[];validation=[];best=None;best_metrics=None;best_step=None
    # Preserve the frozen model's distribution on the input tokens, not the
    # supervised assistant target. Never use the independent runtime suite to
    # select a checkpoint or compute gradients.
    def regularized(pair):
        x,y=pair
        mask=y[:,1:].eq(-100)
        if not bool(mask.any()):return loss(pair)
        for _,a in adapters:a.enabled=False
        with torch.no_grad():
            teacher=model(input_ids=x,use_cache=False).logits[:,:-1][mask].float()
            teacher=torch.nn.functional.softmax(teacher,dim=-1)
        for _,a in adapters:a.enabled=True
        out=model(input_ids=x,labels=y,use_cache=False)
        student=out.logits[:,:-1][mask].float()
        kl=torch.nn.functional.kl_div(torch.nn.functional.log_softmax(student,dim=-1),teacher,reduction="batchmean")
        return out.loss.float()+float(cfg.get("preservation_weight",.15))*kl
    interval=max(5,cfg["steps"]//10)
    for i in range(cfg["steps"]):
        optimizer.zero_grad(set_to_none=True)
        l=regularized(groups["train"][i%len(groups["train"])])
        if not torch.isfinite(l):raise ValueError("Non-finite training loss")
        l.backward()
        torch.nn.utils.clip_grad_norm_(params,1.)
        optimizer.step()
        losses.append(float(l.detach()))
        if (i+1)%interval==0 or i+1==cfg["steps"]:
            measured=score(True);validation.append({"step":i+1,**measured})
            if measured["eval"]<baseline["eval"] and measured["control"]<=baseline["control"]+.05 and (best_metrics is None or measured["eval"]<best_metrics["eval"]):
                best=[p.detach().cpu().clone() for p in params];best_metrics=measured;best_step=i+1
        Path(cfg["progress"]).write_text(json.dumps({"step":i+1,"steps":cfg["steps"],"loss":losses[-1]}))
    if best is not None:
        with torch.no_grad():
            for p,value in zip(params,best):p.copy_(value.to(device))
    candidate=score(True)
    change=math.sqrt(sum(float(torch.linalg.vector_norm(a.b.detach()).cpu())**2 for _,a in adapters))
    a_change=math.sqrt(sum(float(torch.linalg.vector_norm(a.a.detach()-b).cpu())**2 for (_,a),b in zip(adapters,before_a)))
    if not math.isfinite(change) or change<=0:raise ValueError("No finite learned LoRA update")
    export_gguf(cfg["output"],adapters,alpha,architecture)
    import resource
    metrics={"baseline":baseline,"candidate":candidate,"initial_loss":losses[0],"final_loss":losses[-1],
             "a_delta_norm":a_change,"b_norm":change,"rank":rank,"alpha":alpha,"layer":layer,"targets":[n for n,_ in adapters],"device":device,
             "steps":cfg["steps"],"selected_step":best_step,"validation_curve":validation,"architecture":architecture,
             "preservation_weight":float(cfg.get("preservation_weight",.15)),"samples":{k:len(v) for k,v in groups.items()},
             "peak_rss_raw":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
             "gate_passed":candidate["eval"]<baseline["eval"] and candidate["control"]<=baseline["control"]+.05}
    Path(cfg["metrics"]).write_text(json.dumps(metrics,allow_nan=False))

if __name__=="__main__":
    try:run(sys.argv[1])
    except Exception as exc:
        # No raw user examples, model paths, or stack traces in job logs.
        print(type(exc).__name__,file=sys.stderr);sys.exit(1)
