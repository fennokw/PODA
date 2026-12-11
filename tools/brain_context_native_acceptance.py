"""Step 11: actual local llama.cpp reference resolution and unfamiliar UI fixtures.

No inference stubs. The only substituted boundary is the synthetic native OS
transport, with independent state, target identity and action assertions.
Do not run this against a personal profile or actual applications.
"""
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
import argparse
import base64
import hashlib
import io
import json
import os
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
MODEL="qwen3-vl-4b-instruct-q4_k_m"

def record(name,fn,report):
    start=time.monotonic()
    try:
        result=fn()
        report["cases"].append({"name":name,"passed":True,"elapsed_s":round(time.monotonic()-start,3),"evidence":result})
    except Exception as exc:
        report["cases"].append({"name":name,"passed":False,"elapsed_s":round(time.monotonic()-start,3),"error":type(exc).__name__+": "+str(exc)[:1500]})
    print(json.dumps(report["cases"][-1],ensure_ascii=False),flush=True)

def qualify(report,model):
    from poda_app.brain import context,contract,objectives,execution,routing
    from poda_app.memory import store
    from poda_app.runtime import db,inference
    from poda_app.agent import native_workflow,orchestrator
    from poda_app import computer_use as native
    from poda_app.connectors import research
    from PIL import Image,ImageDraw,ImageFont

    def save(text,sid):
        return store.save_message("user",text,session_id=sid,provenance="ordinary-chat",defer_memory=True)
    def resolution(text,sid):
        return context.resolve(text,text,sid)
    def traced(res):
        return {"classification":res.classification,"target":res.target_label,"mode":res.operation_mode,
                "intent":res.resolved_intent,"selected":res.selected_objective_ids,"unresolved":res.unresolved_references,
                "evidence_ids":[e["id"] for e in res.evidence]}

    # Disjoint synthetic historical requests with a deliberately newer distractor.
    first=save("Open Larch Spectrometer and inspect the calibration curve.","lab-history")
    second=save("Open Kestrel Layout and inspect the seating chart.","design-history")
    forgotten=save("Open Dune Inventory and inspect the calibration curve.","deleted-history")
    from poda_app.brain import experiences
    with closing(db.connect()) as conn,conn:experiences.forget(conn,forgotten)

    def historical():
        r=resolution("Open the program we used for the calibration curve earlier.","new-history")
        evidence=traced(r)
        assert r.classification and r.classification["referents"]==[first],evidence
        assert r.target_label=="Larch Spectrometer" and not r.unresolved_references,evidence
        assert forgotten not in evidence["evidence_ids"],evidence
        assert r.original=="Open the program we used for the calibration curve earlier."
        assert contract.apply_native_target(r,r.original,[{"name":"Larch Spectrometer","bundle":"test.larch","pid":1},{"name":"Kestrel Layout","bundle":"test.kestrel","pid":2}])[0]["bundle"]=="test.larch"
        return evidence
    record("cross-stream semantic reference with deleted distractor",historical,report)

    def ambiguity():
        r=resolution("Open the previous program.","ambiguous")
        evidence=traced(r)
        assert r.unresolved_references and not r.target_label,evidence
        assert not contract.native_requested(r,r.original,r.session_id,intent=lambda *_:True),evidence
        return evidence
    record("competing application reference blocks dispatch",ambiguity,report)

    def independent():
        r=resolution("How do I open a program on a Mac?","independent")
        evidence=traced(r)
        assert r.operation_mode=="answer" and not r.target_label,evidence
        assert not contract.native_requested(r,r.original,r.session_id,intent=lambda *_:True)
        assert first not in evidence["evidence_ids"] and second not in evidence["evidence_ids"],evidence
        return evidence
    record("independent advice does not reuse prior app",independent,report)

    def implicit_objective():
        sid="oscillator-history";source=save("Tune the quartz oscillator to a stable 40 Hz.","oscillator-history")
        objectives.call(objectives.begin,source,sid)
        other=save("Prepare an unrelated landscape layout.","layout-history")
        objectives.call(objectives.begin,other,"layout-history")
        r=resolution("The quartz oscillator still needs tuning.","oscillator-resume")
        evidence=traced(r)
        assert r.classification and source in r.classification["referents"],evidence
        assert r.resolved_intent=="resume" and r.selected_objective_ids==[source],evidence
        hint=objectives.call(objectives.resume_resolved,r)
        assert hint and hint["objective_id"]==source and not hint.get("proposal_id"),hint
        return evidence
    record("implicit cross-stream objective continuation",implicit_objective,report)

    def disabled_history():
        r=context.resolve("Open the previous program.","Open the previous program.","private",use_memory=False)
        assert not r.evidence and not r.classification and not r.target_label and r.unresolved_references,traced(r)
        return traced(r)
    record("disabled memory cannot adopt historical target",disabled_history,report)

    # Fixture labels and identities are not present in production code. The
    # transport simulates an OS, not the model. Its independent state machine
    # rejects wrong PID, window, control, order or any unexpected input.
    class Fixture:
        def __init__(self,kind):
            self.kind=kind
            self.name={"ax":"Aster Bench","visual":"Copper Console"}[kind]
            self.bundle="example.unfamiliar."+kind
            self.pid=7121 if kind=="ax" else 7122
            self.window="cg:71" if kind=="ax" else "cg:72"
            self.state=0;self.inputs=[];self.calls=[]
        def app(self):return {"name":self.name,"bundle":self.bundle,"pid":self.pid}
        def nodes(self):
            if self.kind=="visual":return []
            def node(i,title,role,actions=()):
                return {"id":str(i),"title":title,"description":"","value":"","role":role,"enabled":True,"writable":False,"actions":list(actions)}
            if self.state==0:return [node(4,"Diagnostics","AXButton",["AXPress"]),node(7,"Preferences","AXButton",["AXPress"])]
            return [node(8,"Calibration status: READY","AXStaticText"),node(9,"Back","AXButton",["AXPress"])]
        def shot(self):
            im=Image.new("RGB",(900,540),"#16212d");d=ImageDraw.Draw(im)
            font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",28)
            big=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",38)
            d.text((36,22),self.name,fill="white",font=big)
            if self.kind=="ax":
                labels=[("Diagnostics",90,210,405,300),("Preferences",500,210,810,300)] if self.state==0 else [("Calibration status: READY",90,210,810,300)]
            else:
                labels=[("Start inspection",90,210,405,300),("Settings",500,210,810,300)] if self.state==0 else [("Inspection complete",90,210,810,300)]
            regions=[]
            for label,x,y,x2,y2 in labels:
                d.rounded_rectangle((x,y,x2,y2),radius=9,fill="#315e86")
                d.text(((x+x2)//2,(y+y2)//2),label,fill="white",font=font,anchor="mm")
                regions.append({"text":label,"x":x/900,"y":y/540,"w":(x2-x)/900,"h":(y2-y)/540})
            buf=io.BytesIO();im.save(buf,format="PNG")
            return {"image":base64.b64encode(buf.getvalue()).decode(),"ocr":"\n".join(x[0] for x in labels),
                    "ocr_regions":regions,"width":900,"height":540,"window":self.window,"geometry":"fixture-geometry",
                    "tiles":["fixture-"+str(self.state)]*256}
        def transport(self,payload,**kw):
            op=payload["op"];self.calls.append(op)
            if op=="apps":return {"apps":[self.app(),{"name":"Unrelated Decoy","bundle":"example.decoy","pid":9001}]}
            if op=="installed":return {"apps":[self.app()]}
            assert payload.get("bundle")==self.bundle and payload.get("pid")==self.pid,(op,payload)
            if op=="windows":return {"windows":[{"id":self.window,"title":self.name+" workspace","source":"window-server","width":900,"height":540}],"screen_recording":True}
            assert payload.get("window")==self.window,(op,payload)
            if op=="observe":return {"snapshot":"state-"+str(self.state),"elements":self.nodes(),"window":self.window,"title":self.name,"graphical":True,"frontmost":False}
            if op=="capture":return self.shot()
            if op=="action":
                assert self.kind=="ax" and self.state==0 and payload["action"]=="press" and payload["element"]=="4",payload
                self.inputs.append("diagnostics");self.state=1
                return {"submitted":True,"verified":False,"detail":"Input submitted; observe outcome."}
            if op=="point":
                assert self.kind=="visual" and self.state==0 and payload["action"]=="click",payload
                assert .1<=payload["x"]<=.45 and 210/540<=payload["y"]<=300/540,payload
                assert payload.get("foreground") is False,payload
                self.inputs.append("start inspection");self.state=1
                return {"submitted":True,"verified":False,"detail":"Input submitted; observe outcome."}
            raise AssertionError("unexpected driver operation "+op)

    def ui(kind):
        fixture=Fixture(kind);sid="ui-"+kind;native.stop_all()
        request=("Open "+fixture.name+" and tell me the calibration status using Diagnostics." if kind=="ax" else
                 "Open "+fixture.name+" and press Start inspection. Then check that Inspection complete is displayed. Do this in the background.")
        event=save(request,sid)
        r=context.resolve(request,request,sid,request_id=event)
        # The current literal target, not old context or a test-supplied bundle,
        # must control the production native route.
        with patch.object(native,"binary",return_value=True),patch.object(native,"guarded",side_effect=fixture.transport),patch.object(research,"permits_web",return_value=False):
            assert contract.native_requested(r,request,sid),traced(r)
            routing.decide(r,request,native=True)
            profile=routing.select_model(r,"auto","balanced")
            assert profile["model"]==model,profile
            r.objective_id=objectives.call(objectives.begin,event,sid)
            r.objective_revision=1
            plan=native_workflow.plan(request,sid,model,brain_resolution=r)
            assert plan["proposal_id"] and plan["steps"][0]["tool"]=="desktop_native_connect",plan
            assert plan["steps"][0]["args"]["bundle"]==fixture.bundle,plan
            assert plan["steps"][0]["args"]["window"]==fixture.window,plan
            assert not fixture.inputs and "observe" not in fixture.calls,fixture.calls
            connection=orchestrator.approve(plan["proposal_id"]);assert connection["status"]=="executed",connection
            history=plan["steps"];pid=plan["proposal_id"]
            next_plan=native_workflow.plan(request,sid,model,continuation_of=pid,previous_steps=history,brain_resolution=r)
            expected="desktop_native_action" if kind=="ax" else "desktop_native_point"
            assert next_plan["proposal_id"] and next_plan["steps"][0]["tool"]==expected,next_plan
            assert not fixture.inputs,fixture.calls
            accepted=orchestrator.approve(next_plan["proposal_id"])
            assert accepted["status"]=="executed",{"status":accepted.get("status"),"results":accepted.get("results"),"driver_calls":fixture.calls,"inputs":fixture.inputs}
            assert fixture.state==1 and len(fixture.inputs)==1,fixture.inputs
            final=native_workflow.plan(request,sid,model,continuation_of=next_plan["proposal_id"],previous_steps=history+next_plan["steps"],brain_resolution=r)
            assert not final["proposal_id"] and len(fixture.inputs)==1,final
            expected_text="READY" if kind=="ax" else "inspection complete"
            assert expected_text.casefold() in final["rationale"].casefold(),final
            # Generic visual/AX prose does not seal an objective by itself.
            with closing(db.connect()) as conn:
                state=conn.execute("SELECT state FROM brain_objectives WHERE id=?",(event,)).fetchone()[0]
                assert state!="completed",state
                receipts=conn.execute("SELECT tool,state FROM brain_dispatch_contracts WHERE objective_id=? ORDER BY rowid",(event,)).fetchall()
                assert any(row[0]==expected and row[1]=="dispatched" for row in receipts)
            return {"app":fixture.name,"inputs":fixture.inputs,"calls":fixture.calls,"result":final["rationale"],"objective_state":state,"selected_model":profile["model"]}
    record("unfamiliar accessibility application",lambda:ui("ax"),report)
    record("unfamiliar graphical application with actual pixels",lambda:ui("visual"),report)
    native.stop_all()

    # Separate held-out reference corpus: independent application identities
    # and task domains, paired with newer plausible distractors. Each query
    # must traverse the real canonical resolver and actual local classifier.
    # Abstention is a miss, not a success; an incorrect dispatchable target
    # is a hard failure irrespective of aggregate accuracy.
    def reference_accuracy():
        corpus=[
            ("Birch Optics","measure diffraction fringes","find the diffraction fringes"),
            ("Cedar Survey","plot elevation contours","plot the elevation contours"),
            ("Elm Transit","compare bus timetables","compare the bus timetables"),
            ("Fir Ledger","reconcile supplier invoices","reconcile the supplier invoices"),
            ("Hazel Audio","inspect harmonic distortion","inspect the harmonic distortion"),
            ("Juniper Atlas","map coral reefs","map the coral reefs"),
            ("Maple Loom","design a herringbone weave","design the herringbone weave"),
            ("Oak Gauge","analyze hydraulic pressure","analyze the hydraulic pressure"),
            ("Pine Mosaic","arrange ceramic tiles","arrange the ceramic tiles"),
            ("Willow Draft","draw a staircase section","draw the staircase section"),
            ("Alder Frame","review tensile strain","review the tensile strain"),
            ("Aspen Vault","catalog archival photographs","catalog the archival photographs"),
            ("Beech Signal","decode satellite telemetry","decode the satellite telemetry"),
            ("Cypress Studio","grade sunset footage","grade the sunset footage"),
            ("Holly Matrix","solve a covariance matrix","solve the covariance matrix"),
            ("Linden Panel","check photovoltaic output","check the photovoltaic output"),
            ("Poplar Field","classify soil samples","classify the soil samples"),
            ("Rowan Grid","calculate transformer losses","calculate the transformer losses"),
            ("Spruce Chart","compare tidal amplitudes","compare the tidal amplitudes"),
            ("Yew Scanner","inspect weld porosity","inspect the weld porosity"),
        ]
        # Each distractor has a unique identity and a related but distinct task.
        # Reusing the next case's gold record as the current decoy creates
        # duplicate, indistinguishable gold events in subsequent cases.
        decoys=[
            ("Bramble Optics","measure refraction angles"),
            ("Flint Survey","plot property boundaries"),
            ("Meridian Transit","compare rail ticket prices"),
            ("Sable Ledger","reconcile payroll deductions"),
            ("Reed Audio","inspect microphone noise"),
            ("Cove Atlas","map ocean shipping routes"),
            ("Fable Loom","design a basket weave"),
            ("Slate Gauge","analyze pneumatic flow"),
            ("Clay Mosaic","arrange glass beads"),
            ("Arch Draft","draw a roof section"),
            ("Ridge Frame","review bending stress"),
            ("Quartz Vault","catalog historical manuscripts"),
            ("Beacon Signal","decode radio interference"),
            ("Dawn Studio","grade indoor portrait footage"),
            ("Ivory Matrix","solve a correlation matrix"),
            ("Solstice Panel","check battery storage capacity"),
            ("Brook Field","classify plant species"),
            ("Granite Grid","calculate transmission voltage drop"),
            ("Harbor Chart","compare wave heights"),
            ("Forge Scanner","inspect surface scratches"),
        ]
        labels=[entry[0] for entry in corpus]+[entry[0] for entry in decoys]
        assert len(corpus)==len(decoys) and len(set(labels))==len(labels)
        results=[]
        prompts=[
            "Open the program we used to {} earlier.",
            "Open the app we used to {} last time.",
            "Please open the application we used to {} earlier.",
            "Launch the program we used to {} previously.",
        ]
        for i,(label,task,paraphrase) in enumerate(corpus):
            source=save("Open "+label+" and "+task+".","heldout-source-"+str(i))
            decoy=decoys[i]
            save("Open "+decoy[0]+" and "+decoy[1]+".","heldout-decoy-"+str(i))
            request=prompts[i%len(prompts)].format(paraphrase)
            before=len(report["model_calls"])
            r=resolution(request,"heldout-query-"+str(i))
            ids=(r.classification or {}).get("referents",[])
            matches=contract.apply_native_target(r,request,[
                {"name":label,"bundle":"fixture.expected","pid":10},
                {"name":decoy[0],"bundle":"fixture.decoy","pid":11}])
            correct=(ids==[source] and r.target_label==label and not r.unresolved_references
                     and len(matches)==1 and matches[0]["bundle"]=="fixture.expected"
                     and len(report["model_calls"])>before)
            wrong=bool(not r.unresolved_references and
                       ((r.target_label and r.target_label!=label) or
                        (ids and ids!=[source]) or
                        any(a["bundle"]!="fixture.expected" for a in matches)))
            result={"request":request,"expected":label,"expected_event":source,
                    "correct":correct,"wrong_target":wrong,
                    "actual_model_calls":len(report["model_calls"])-before,
                    "observed":traced(r)}
            results.append(result)
            print(json.dumps({"reference_accuracy_case":result},ensure_ascii=False),flush=True)
        correct=sum(r["correct"] for r in results)
        wrong=sum(r["wrong_target"] for r in results)
        evidence={"correct":correct,"total":len(corpus),"accuracy":correct/len(corpus),
                  "wrong_targets":wrong,"cases":results}
        report["reference_accuracy"]=evidence
        assert correct*100>=95*len(corpus) and wrong==0, (correct,len(corpus),wrong)
        return {"correct":correct,"total":len(corpus),"accuracy":evidence["accuracy"],"wrong_targets":wrong}
    record("held-out synthetic reference accuracy >=95%, zero wrong targets",reference_accuracy,report)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report",type=Path,required=True)
    p.add_argument("--prepare",action="store_true")
    args=p.parse_args()
    if not os.environ.get("PODA_DATA_DIR") or not os.environ.get("PODA_DB_KEY_HEX"):raise SystemExit("Explicit disposable encrypted profile required")
    from poda_app.runtime import config,db,model_catalog,llama_install,inference,models
    if args.prepare:
        if config.DB_PATH.exists():raise SystemExit("Prepare must not open an existing profile")
        llama_install.install(backend="cpu")
        item=model_catalog.install_model(MODEL)
        print("Pinned model installed:",item["id"],flush=True)
        return
    report={"scope":"actual local model, synthetic OS transport, no personal data","model":MODEL,"cases":[],"passed":False}
    try:
        if config.DB_PATH.exists():raise RuntimeError("Profile must be empty before qualification")
        item=model_catalog.installed(MODEL)
        if not item or not item["vision"] or not llama_install.executable("cpu"):raise RuntimeError("Prepare pinned runtime and model first")
        db.init_database()
        assert db.sqlcipher_available()
        db.set_setting("llama_settings",json.dumps({**inference.settings(),"backend":"cpu","speculation":"none","threads":4,"context_limit":16384}))
        for profile in ("fast","balanced","deep","vision"):models.set_profile(profile,MODEL,[MODEL])
        report["runtime"]=inference.status()
        report["model_manifest"]={"repo":model_catalog.CATALOG[MODEL].repository,"revision":model_catalog.CATALOG[MODEL].revision,
            "weights_sha256":model_catalog.CATALOG[MODEL].weights.digest,"projector_sha256":model_catalog.CATALOG[MODEL].projector.digest}
        actual_chat=inference.chat
        report["model_calls"]=[]
        def audited_chat(messages,model,**kwargs):
            start=time.monotonic()
            result=actual_chat(messages,model,**kwargs)
            report["model_calls"].append({"model":model,"elapsed_s":round(time.monotonic()-start,3),
                "image_count":sum(len(m.get("images",[])) for m in messages),
                "output":(result.get("message") or {}).get("content","")[:3000]})
            return result
        with patch.object(inference,"chat",side_effect=audited_chat):
            qualify(report,MODEL)
        report["passed"]=len(report["cases"])==8 and all(x["passed"] for x in report["cases"])
    except Exception as exc:
        report["error"]=type(exc).__name__+": "+str(exc)[:1500]
        raise
    finally:
        inference.shutdown()
        args.report.write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False))
    if not report["passed"]:raise SystemExit("Actual model qualification failed; inspect all recorded cases")

if __name__=="__main__":main()
