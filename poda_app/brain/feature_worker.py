"""Real contrastive residual direction and controlled next-token intervention."""
import json,sys,math
from pathlib import Path

def run(path):
    import torch
    from transformers import AutoModelForCausalLM,AutoTokenizer
    c=json.loads(Path(path).read_text())
    torch.manual_seed(42);torch.set_num_threads(2)
    device="mps" if torch.backends.mps.is_available() else "cpu"
    model=AutoModelForCausalLM.from_pretrained(c["source"],local_files_only=True,trust_remote_code=False,use_safetensors=True,torch_dtype=torch.float16 if device=="mps" else "auto")
    if model.config.model_type not in {"llama","qwen2"} or not 0<=c["layer"]<len(model.model.layers):raise ValueError("Unsupported layer or architecture")
    model.eval().requires_grad_(False).to(device)
    tokenizer=AutoTokenizer.from_pretrained(c["source"],local_files_only=True,trust_remote_code=False)
    layer=model.model.layers[c["layer"]]
    def hidden(output):return output[0] if isinstance(output,tuple) else output
    def tokens(prompt):
        if tokenizer.chat_template:
            ids=tokenizer.apply_chat_template([{"role":"user","content":prompt}],tokenize=True,add_generation_prompt=True,return_dict=False)
        else:ids=tokenizer.encode(prompt)
        if not 1<=len(ids)<=384:raise ValueError("Prompt exceeds token budget")
        return torch.tensor([ids],device=device)
    @torch.no_grad()
    def capture(prompt):
        states=[]
        def hook(module,args,out):states.append(hidden(out)[0,-1].detach().float().cpu())
        h=layer.register_forward_hook(hook)
        try:model(input_ids=tokens(prompt),use_cache=False)
        finally:h.remove()
        return states[0]
    pos=torch.stack([capture(p) for p in c["positive"]]);neg=torch.stack([capture(p) for p in c["negative"]])
    difference=pos.mean(0)-neg.mean(0);norm=float(difference.norm())
    if not math.isfinite(norm) or norm<=1e-8:raise ValueError("No finite nonzero contrast")
    direction=difference/norm
    shift=direction.to(device)*c["strength"]*norm
    @torch.no_grad()
    def logits(prompt,steer):
        def hook(module,args,out):
            a=hidden(out).clone()
            a[:,-1,:]+=shift.to(a.dtype)
            return (a,*out[1:]) if isinstance(out,tuple) else a
        h=layer.register_forward_hook(hook) if steer else None
        try:return model(input_ids=tokens(prompt),use_cache=False).logits[0,-1].float().cpu()
        finally:
            if h:h.remove()
    tests=[]
    for p in c["heldout"]:
        base=logits(p,False);edited=logits(p,True)
        restored=logits(p,False)
        rollback_delta=float((restored-base).abs().max())
        if rollback_delta != 0.0:
            raise ValueError("Removing the intervention failed to reproduce the frozen logits")
        bp=base.log_softmax(0);ep=edited.log_softmax(0)
        tests.append({"prompt_index":len(tests),"projection":float(capture(p)@direction),"baseline_top_token_id":int(base.argmax()),
          "steered_top_token_id":int(edited.argmax()),"logit_delta_l2":float((edited-base).norm()),
          "rollback_max_abs_logit_delta":rollback_delta,"kl_base_to_steered":float((bp.exp()*(bp-ep)).sum())})
    data={"architecture":model.config.model_type,"parameter_dtype":str(next(model.parameters()).dtype),"direction":direction.tolist(),"contrast_norm":norm,"positive_projection_mean":float((pos@direction).mean()),
          "negative_projection_mean":float((neg@direction).mean()),"heldout":tests,"device":device,"method":"last-token residual addition; no semantic localization established"}
    Path(c["result"]).write_text(json.dumps(data,allow_nan=False))
if __name__=="__main__":run(sys.argv[1])
