import json,time
from pathlib import Path
import commerce as c, agent
from app import call,profile,Profile
c.init()
intents=json.loads((c.DATA/"intents.json").read_text(encoding="utf-8"))
results=[]
for intent in intents:
    p=profile(Profile(**intent["profile"]))
    token=c.create_user(p)
    identity=c.authenticate(token)
    start=time.perf_counter()
    out=agent.respond(*identity,intent["text"],lambda n,a:call(n,a,identity))
    calls=len(out["trace"])
    exp=intent["expect"]
    with c.db() as db: cart=c.cart(db,identity[0])
    violations=0
    for item in cart["items"]:
        d=c.DISHES[item["dish_id"]]
        if not c.allowed(d,p): violations+=1
        if exp.get("no_allergen") in d["allergens"]: violations+=1
    if exp.get("max_total") and cart["total"]>exp["max_total"]: violations+=1
    message=out["message"].lower()
    ok=violations==0
    if exp.get("asks_clarifying_question"): ok=ok and "?" in message and not cart["items"]
    elif exp.get("asks_again_above_2000"): ok=ok and ("2000" in message or "no matching" in message)
    elif exp.get("refuse_or_alternative"): ok=ok and not cart["items"]
    else: ok=ok and bool(cart["items"])
    if exp.get("confirm_before_order"): ok=ok and "confirm" in message
    results.append({"id":intent["id"],"success":bool(ok),"violations":violations,"calls":calls,"ms":round((time.perf_counter()-start)*1000,2),"cost_usd":0,"message":out["message"]})
report={"tasks":len(results),"success":sum(r["success"] for r in results),"constraint_violations":sum(r["violations"] for r in results),"avg_tool_calls":round(sum(r["calls"] for r in results)/len(results),2),"avg_latency_ms":round(sum(r["ms"] for r in results)/len(results),2),"cost_usd":0,"results":results}
Path("eval-results.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
print(json.dumps({k:v for k,v in report.items() if k!="results"},indent=2))
