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
import time

# Only fixed stage/category identifiers may leave the private worker.
STAGES = frozenset({"startup", "dependencies", "configuration", "model_load", "tokenizer", "device_placement", "target_shapes", "dataset_encoding", "prefix_cache", "baseline_loss", "training_forward", "training_gradient", "validation_loss", "export", "metrics"})
_STAGE = "startup"

def stage(name):
    global _STAGE
    if name not in STAGES:raise ValueError("Unknown training stage")
    _STAGE = name

def failure_code(exc):
    # Never persist the exception message; classify only a fixed vocabulary.
    message=str(exc).lower()
    category="runtime" if isinstance(exc,RuntimeError) else "invalid_input" if isinstance(exc,ValueError) else "dependency" if isinstance(exc,ImportError) else "io" if isinstance(exc,OSError) else "unexpected"
    if "out of memory" in message or "allocation failed" in message:category="memory_budget"
    elif "not implemented" in message or "not supported" in message:category="unsupported_operation"
    elif "non-finite supervised" in message:category="nonfinite_supervised"
    elif "non-finite preservation" in message:category="nonfinite_preservation"
    elif "non-finite" in message or "nonfinite" in message:category="nonfinite_gradient"
    elif "dtype" in message or "scalar type" in message:category="precision"
    elif "shape" in message or "dimension" in message:category="tensor_shape"
    return _STAGE+":"+category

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

class FrozenPrefix:
    """Cache only the frozen prefix, never an adapted activation.

    Capture the actual architecture-specific causal mask and rotary metadata
    from the original model. The cached suffix is checked against a complete
    forward before use. The cache is private RAM, bounded, and job-local.
    """
    def __init__(self,model,first,device,budget=256*1024**2):
        import torch
        self.torch=torch
        self.model=model
        self.layers=list(model.model.layers[first:])
        self.device=device
        self.budget=budget
        self.bytes=0
        self.hits=0
        self.verified=0
        self.rejected=0
        self.released=False
        self.released_bytes=0

    def _copy(self,value,device,memo,usage=None):
        torch=self.torch
        if isinstance(value,torch.Tensor):
            key=id(value)
            if key not in memo:
                if usage is not None:
                    usage[0]+=value.numel()*value.element_size()
                    if self.bytes+usage[0]>self.budget:raise MemoryError("Activation cache budget")
                memo[key]=value.detach().to(device=device,copy=True)
            return memo[key]
        if isinstance(value,tuple):return tuple(self._copy(v,device,memo,usage) for v in value)
        if isinstance(value,list):return [self._copy(v,device,memo,usage) for v in value]
        if isinstance(value,dict):return {k:self._copy(v,device,memo,usage) for k,v in value.items()}
        if value is None or isinstance(value,(bool,int,float,str)):return value
        raise ValueError("Unsupported decoder metadata")

    def prepare(self,x):
        if self.released:raise RuntimeError('Frozen prefix was released')
        torch=self.torch
        calls=[];handles=[];hidden=None
        def capture(module,args,kwargs):
            nonlocal hidden
            kwargs=dict(kwargs)
            state=args[0] if args else kwargs.pop("hidden_states")
            if hidden is None:hidden=state
            calls.append((args[1:],kwargs))
        try:
            for layer in self.layers:handles.append(layer.register_forward_pre_hook(capture,with_kwargs=True))
            with torch.no_grad():reference=self.model(input_ids=x,use_cache=False).logits
        finally:
            for handle in handles:handle.remove()
        if hidden is None or len(calls)!=len(self.layers):raise ValueError("Unsupported decoder execution")
        usage=[0]
        try:
            cached=self._copy((hidden,calls),"cpu",{},usage)
        except (MemoryError, ValueError):
            # An optional acceleration cannot determine training eligibility.
            self.rejected+=1
            return None,reference
        with torch.no_grad():
            replay=self.forward(cached)
            tolerance=1e-3 if reference.dtype==torch.float16 else 1e-4
            if not torch.allclose(reference.float(),replay.float(),rtol=tolerance,atol=tolerance):
                # Keep the original tolerance. Never use a non-equivalent replay.
                self.rejected+=1
                return None,reference
        self.verified+=1
        self.bytes+=usage[0]
        return cached,reference

    def forward(self,cached,positions=None):
        hidden,calls=self._copy(cached,self.device,{})
        for layer,(args,kwargs) in zip(self.layers,calls):
            result=layer(hidden,*args,**kwargs)
            hidden=result[0] if isinstance(result,tuple) else result
        hidden=self.model.model.norm(hidden)
        if positions is not None:hidden=hidden.index_select(1,positions)
        return self.model.lm_head(hidden)

    def release_frozen(self,prepared):
        """Release frozen prefix only when every input has an exact cached path.
        The tied output head retains its parameter; no checkpoint is modified.
        """
        if self.released:return self.released_bytes
        if not prepared or any(item[0] is None for item in prepared.values()):return 0
        import gc
        torch=self.torch
        before=sum(p.numel()*p.element_size() for p in self.model.parameters())
        self.model.model.layers=torch.nn.ModuleList(self.layers)
        if hasattr(self.model.model,"embed_tokens"):
            self.model.model.embed_tokens=torch.nn.Identity()
        self.released=True
        self.released_bytes=before-sum(p.numel()*p.element_size() for p in self.model.parameters())
        gc.collect()
        if self.device=="mps":torch.mps.empty_cache()
        return self.released_bytes

    def logits(self,x,cached,positions=None):
        if cached is None:
            if self.released:raise RuntimeError("Uncached input after frozen-prefix release")
            logits=self.model(input_ids=x,use_cache=False).logits
            return logits if positions is None else logits.index_select(1,positions)
        self.hits+=1
        return self.forward(cached) if positions is None else self.forward(cached,positions)

def shifted_loss(logits,labels,prefix_length):
    import torch
    prediction=logits[:,prefix_length-1:-1,:].float().contiguous()
    target=labels[:,prefix_length:].contiguous()
    return torch.nn.functional.cross_entropy(prediction.reshape(-1,prediction.shape[-1]),target.reshape(-1))

def teacher_log_probs(logits,prefix_length):
    import torch
    return torch.nn.functional.log_softmax(logits[:,:prefix_length-1].float(),dim=-1)

def preservation_loss(logits,teacher,prefix_length):
    student=teacher_log_probs(logits,prefix_length)
    return (teacher.exp()*(teacher-student)).sum()/(prefix_length-1)

PRESERVATION_POSITION_BUDGET=12

def training_tokens(tokenizer,architecture,system_prompt,input_text,target_text):
    """Use the same system message and non-thinking template as isolated inference.

    The target is only the reviewed assistant completion. No held-out runtime
    examples or answers enter the training context.
    """
    prompt=[{"role":"system","content":system_prompt},{"role":"user","content":input_text}]
    if tokenizer.chat_template:
        options={"enable_thinking":False} if architecture=="qwen3" else {}
        prefix=tokenizer.apply_chat_template(prompt,tokenize=True,add_generation_prompt=True,return_dict=False,**options)
        full=tokenizer.apply_chat_template(prompt+[{"role":"assistant","content":target_text}],tokenize=True,add_generation_prompt=False,return_dict=False,**options)
        if full[:len(prefix)]!=prefix:raise ValueError("Chat template prefix is not compatible")
    else:
        prefix=tokenizer.encode("System: "+system_prompt+"\nUser: "+input_text+"\nAssistant: ",add_special_tokens=True)
        target=tokenizer.encode(target_text,add_special_tokens=False)
        full=prefix+target+([tokenizer.eos_token_id] if tokenizer.eos_token_id is not None else [])
    return prefix,full

def prediction_positions(prefix_length,sequence_length,budget=PRESERVATION_POSITION_BUDGET):
    """Bound only the training KL sample, not supervised loss or evaluation.

    Deterministic evenly spaced prompt positions cover the fixed policy and
    user context. Every assistant target position remains supervised. This
    avoids projecting a large fixed policy through the vocabulary at each step.
    """
    if not 1<=prefix_length<sequence_length or budget<2:raise ValueError("Invalid prediction positions")
    n=prefix_length-1
    keep=list(range(n)) if n<=budget else [i*(n-1)//(budget-1) for i in range(budget)]
    return keep,list(range(prefix_length-1,sequence_length-1))

def selected_loss(logits,labels,prefix_length):
    import torch
    target=labels[:,prefix_length:].contiguous()
    if logits.shape[1]!=target.shape[1]:raise ValueError("Incomplete supervised prediction positions")
    return torch.nn.functional.cross_entropy(logits.float().reshape(-1,logits.shape[-1]),target.reshape(-1))

def selected_preservation(logits,teacher):
    import torch
    student=torch.nn.functional.log_softmax(logits.float(),dim=-1)
    return (teacher.exp()*(teacher-student)).sum()/teacher.shape[1]

def choose_device(requested,mps_available,working_set,parameter_bytes):
    """Conservative working-set preflight before frozen-prefix preparation."""
    if requested not in {"auto","cpu","mps"}:raise ValueError("Unsupported local training device")
    if requested=="cpu":return "cpu","explicit_cpu"
    if not mps_available:
        if requested=="mps":raise ValueError("Requested MPS device is unavailable")
        return "cpu","mps_unavailable"
    required=parameter_bytes+max(1024**3,parameter_bytes//4)
    if not working_set or required>working_set:
        if requested=="mps":raise ValueError("Requested MPS working set below conservative budget")
        return "cpu","mps_working_set_budget"
    return "mps","within_working_set_budget"

def restore_parent(parent, adapters):
    import hashlib
    import numpy as np
    import torch
    with open(parent["path"], "rb") as file, torch.no_grad():
        if hashlib.file_digest(file, "sha256").hexdigest() != parent["sha256"]:
            raise ValueError("Parent bytes changed before initialization")
        for name, factors in adapters:
            for suffix, parameter in ((".lora_a", factors.a), (".lora_b", factors.b)):
                file.seek(parent["offsets"][name + suffix])
                values = np.fromfile(file, dtype="<f4", count=parameter.numel())
                if values.size != parameter.numel() or not np.isfinite(values).all():
                    raise ValueError("Invalid parent numerical factors")
                parameter.copy_(torch.from_numpy(values.reshape(tuple(parameter.shape))))


def replay_order(examples, seed):
    """Interleave sources throughout each pass without dropping examples."""
    import random
    from itertools import zip_longest
    batches = {}
    for index, example in enumerate(examples):
        batches.setdefault(example.get("source_index", 0), []).append(index)
    if len(batches) == 1:
        return list(range(len(examples)))
    rng = random.Random(seed)
    for indices in batches.values():
        rng.shuffle(indices)
    return [index for row in zip_longest(*batches.values()) for index in row if index is not None]


def run(job_path):
    began=time.monotonic()
    # Network-denied subprocess; environment also disables library downloads.
    stage("dependencies")
    import torch
    from transformers import AutoModelForCausalLM,AutoTokenizer
    stage("configuration")
    cfg=json.loads(Path(job_path).read_text())
    root=Path(cfg["source"])
    torch.manual_seed(cfg["seed"])
    torch.set_num_threads(max(1,min(4,os.cpu_count() or 2)))
    # Actual Qwen BF16/MPS acceptance produced nonfinite gradients even
    # with finite forward loss. Use FP32 and eager attention for Qwen rather
    # than accepting or clipping invalid gradients. Frozen base parameters
    # still have no optimizer state.
    architecture=cfg.get("architecture","llama")
    requested=cfg.get("requested_device","auto")
    mps_available=torch.backends.mps.is_available()
    working_set=int(torch.mps.recommended_max_memory()) if mps_available and hasattr(torch.mps,"recommended_max_memory") else 0
    from safetensors import safe_open
    parameter_count=0
    for shard in sorted(root.glob("*.safetensors")):
        with safe_open(str(shard),framework="pt",device="cpu") as source:
            parameter_count+=sum(math.prod(source.get_slice(key).get_shape()) for key in source.keys())
    if not parameter_count:raise ValueError("Missing checkpoint parameters")
    parameter_bytes=parameter_count*(2 if architecture=="llama" else 4)
    device,device_reason=choose_device(requested,mps_available,working_set,parameter_bytes)
    dtype=torch.float16 if device=="mps" and architecture=="llama" else torch.float32
    stage("model_load")
    model=AutoModelForCausalLM.from_pretrained(str(root),local_files_only=True,trust_remote_code=False,use_safetensors=True,torch_dtype=dtype,attn_implementation="eager")
    if architecture not in {"llama","qwen2","qwen3"} or model.config.model_type!=architecture or getattr(model.config,"num_hidden_layers",0)!=cfg["layers"]:
        raise ValueError("Only the declared standard text architecture is supported")
    stage("tokenizer")
    tokenizer=AutoTokenizer.from_pretrained(str(root),local_files_only=True,trust_remote_code=False)
    stage("device_placement")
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
    stage("target_shapes")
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
    parent = cfg.get("parent")
    if parent:
        restore_parent(parent, adapters)
    params=[p for _,a in adapters for p in (a.a,a.b)]
    stage("dataset_encoding")
    def encode(e):
        prefix,full=training_tokens(tokenizer,architecture,cfg["system_prompt"],e["input"],e["target"])
        if len(full)>cfg["max_tokens"] or len(full)<=len(prefix):raise ValueError("Training example exceeds token budget or has no target")
        labels=[-100]*len(prefix)+full[len(prefix):]
        return torch.tensor([full],device=device),torch.tensor([labels],device=device),len(prefix)
    groups={k:[encode(e) for e in cfg["examples"] if e["split"]==k] for k in ("train","eval","control")}
    train_examples = [e for e in cfg["examples"] if e["split"] == "train"]
    order = replay_order(train_examples, cfg["seed"])
    validation_sources = [e.get("source_index", 0) for e in cfg["examples"] if e["split"] == "eval"]
    # All adapted projections lie in this suffix. Lower layers and their
    # parameters are frozen; repeated forward computation is unnecessary.
    stage("prefix_cache")
    suffix=FrozenPrefix(model,min(t["layer"] for t in targets),device)
    teacher_budget=256*1024**2
    teacher_bytes=0
    prepared={}
    positions={}
    for _,adapted in adapters:adapted.enabled=False
    with torch.no_grad():
        for split,pairs in groups.items():
            for pair in pairs:
                x,y,prefix_length=pair
                prompt_positions,target_positions=prediction_positions(prefix_length,x.shape[1])
                prefix_index=torch.tensor(prompt_positions,dtype=torch.long,device=device)
                target_index=torch.tensor(target_positions,dtype=torch.long,device=device)
                all_index=torch.cat((prefix_index,target_index))
                positions[id(pair)]=(prefix_index,target_index,all_index)
                cached,reference=suffix.prepare(x)
                teacher=None
                if split=="train" and prompt_positions:
                    required=reference.shape[-1]*len(prompt_positions)*4
                    if teacher_bytes+required<=teacher_budget:
                        teacher=torch.nn.functional.log_softmax(reference.index_select(1,prefix_index).float(),dim=-1).to("cpu",copy=True)
                        teacher_bytes+=teacher.numel()*teacher.element_size()
                prepared[id(pair)]=(cached,teacher)
                del reference
                Path(cfg["progress"]).write_text(json.dumps({"phase":"prefix_cache","prepared":len(prepared),"total":sum(map(len,groups.values()))}))
    suffix.release_frozen(prepared)
    for _,adapted in adapters:adapted.enabled=True
    def logits(pair,index):
        return suffix.logits(pair[0],prepared[id(pair)][0],index)
    def loss(pair):
        x,y,prefix_length=pair
        return selected_loss(logits(pair,positions[id(pair)][1]),y,prefix_length)
    def score(enabled):
        for _,adapted in adapters:adapted.enabled=enabled
        with torch.no_grad():
            errors = [float(loss(pair)) for pair in groups["eval"]]
            scores = {"eval": sum(errors) / len(errors),
                      "control": sum(float(loss(p)) for p in groups["control"]) / len(groups["control"])}
            for source in set(validation_sources):
                values = [v for v, index in zip(errors, validation_sources) if index == source]
                scores[f"source_{source}"] = sum(values) / len(values)
            return scores
    stage("baseline_loss")
    baseline=score(False)
    if not all(math.isfinite(v) for v in baseline.values()):raise ValueError("Non-finite supervised baseline")
    for _,adapted in adapters:adapted.enabled=True
    initial = score(True) if parent else baseline
    def qualified(measured):
        if not all(math.isfinite(value) for value in measured.values()):
            return False
        if measured["eval"] >= baseline["eval"] or measured["control"] > baseline["control"] + .05:
            return False
        if parent:
            if measured["source_0"] >= min(initial["source_0"], baseline["source_0"]):
                return False
            return all(measured[f"source_{i}"] <= initial[f"source_{i}"] + .05
                       for i in set(validation_sources) if i)
        return True

    optimizer=torch.optim.AdamW(params,lr=cfg["learning_rate"])
    before_a=[a.a.detach().clone() for _,a in adapters]
    losses=[];validation=[];best=None;best_metrics=None;best_step=None
    # Preserve the frozen model's distribution on the input tokens, not the
    # supervised assistant target. Never use the independent runtime suite to
    # select a checkpoint or compute gradients.
    def regularized(pair):
        x,y,prefix_length=pair
        prefix_index,target_index,all_index=positions[id(pair)]
        prefix_predictions=len(prefix_index)
        if prefix_predictions<=0:return loss(pair)
        teacher=prepared[id(pair)][1]
        if teacher is None:
            for _,a in adapters:a.enabled=False
            try:
                with torch.no_grad():teacher=torch.nn.functional.log_softmax(logits(pair,prefix_index).float(),dim=-1)
            finally:
                for _,a in adapters:a.enabled=True
        else:
            teacher=teacher.to(device)
        out=logits(pair,all_index)
        kl=selected_preservation(out[:,:prefix_predictions],teacher)
        supervised=selected_loss(out[:,prefix_predictions:],y,prefix_length)
        if not bool(torch.isfinite(supervised)):raise ValueError("Non-finite supervised training loss")
        if not bool(torch.isfinite(kl)):raise ValueError("Non-finite preservation loss")
        return supervised+float(cfg.get("preservation_weight",.15))*kl
    interval=max(5,cfg["steps"]//10)
    stop_reason="step_budget"
    for i in range(cfg["steps"]):
        optimizer.zero_grad(set_to_none=True)
        stage("training_forward")
        l=regularized(groups["train"][order[i % len(order)]])
        if not bool(torch.isfinite(l)):raise ValueError("Non-finite supervised combined loss")
        stage("training_gradient")
        l.backward()
        torch.nn.utils.clip_grad_norm_(params,1.,error_if_nonfinite=True)
        optimizer.step()
        losses.append(float(l.detach()))
        if (i+1)%interval==0 or i+1==cfg["steps"]:
            stage("validation_loss")
            measured=score(True);validation.append({"step":i+1,**measured})
            if qualified(measured) and (best_metrics is None or measured["source_0"] < best_metrics["source_0"]):
                best=[p.detach().cpu().clone() for p in params];best_metrics=measured;best_step=i+1
        # The step count is an upper budget, not a promise to discard a
        # validated checkpoint if the resource deadline is near. Leave a
        # reserve for final validation/export. No behavioral test is consulted.
        Path(cfg["progress"]).write_text(json.dumps({"step":i+1,"steps":cfg["steps"],"loss":losses[-1],"validated_checkpoint":best_step}))
        if best is not None and time.monotonic()-began>=1500 and i+1<cfg["steps"]:
            stop_reason="validated_checkpoint_before_deadline"
            break
    if best is not None:
        with torch.no_grad():
            for p,value in zip(params,best):p.copy_(value.to(device))
    stage("validation_loss")
    candidate=score(True)
    change=math.sqrt(sum(float(torch.linalg.vector_norm(a.b.detach()).cpu())**2 for _,a in adapters))
    a_change=math.sqrt(sum(float(torch.linalg.vector_norm(a.a.detach()-b).cpu())**2 for (_,a),b in zip(adapters,before_a)))
    if not math.isfinite(change) or change<=0:raise ValueError("No finite learned LoRA update")
    stage("export")
    export_gguf(cfg["output"],adapters,alpha,architecture)
    stage("metrics")
    import resource
    metrics={"baseline":baseline,"candidate":candidate,"initial_loss":losses[0],"final_loss":losses[-1],
             "a_delta_norm":a_change,"b_norm":change,"rank":rank,"alpha":alpha,"layer":layer,"targets":[n for n,_ in adapters],"device":device,"device_reason":device_reason,"requested_device":requested,"mps_working_set_bytes":working_set,"estimated_parameter_bytes":parameter_bytes,
             "steps":cfg["steps"],"steps_executed":len(losses),"stop_reason":stop_reason,"training_dtype":str(dtype),"prefix_cache":{"verified_examples":suffix.verified,"rejected_examples":suffix.rejected,"hits":suffix.hits,"bytes":suffix.bytes,"teacher_bytes":teacher_bytes,"frozen_parameter_bytes_released":suffix.released_bytes},"selected_step":best_step,"validation_curve":validation,"architecture":architecture,
             "response_policy":cfg["response_policy"],"preservation_position_budget":PRESERVATION_POSITION_BUDGET,"preservation_weight":float(cfg.get("preservation_weight",.15)),"samples":{k:len(v) for k,v in groups.items()},
             "peak_rss_raw":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
             "parent_sha256":parent["sha256"] if parent else None,"initial_validation":initial,
             "gate_passed":best_step is not None and qualified(candidate)}
    Path(cfg["metrics"]).write_text(json.dumps(metrics,allow_nan=False))

if __name__=="__main__":
    try:run(sys.argv[1])
    except Exception as exc:
        # No raw user examples, model paths, or stack traces in job logs.
        try:
            cfg=json.loads(Path(sys.argv[1]).read_text())
            Path(cfg["failure"]).write_text(json.dumps({"code":failure_code(exc)}))
        except (OSError,ValueError,KeyError,IndexError):pass
        sys.exit(1)
