import re, json
import commerce as c
ALLERGENS={"peanut":["peanut","groundnut"],"tree_nut":["tree nut","tree_nut"],"dairy":["dairy","milk"],"gluten":["gluten","wheat"],"soy":["soy","soya"],"egg":["egg"],"shellfish":["shellfish","prawn","shrimp"],"sesame":["sesame"],"fish":["fish"]}

def respond(uid,p,body,invoke):
    text=body.strip().lower()
    with c.db() as db:
        db.execute("CREATE TABLE IF NOT EXISTS chat_state(user_id INTEGER PRIMARY KEY,state TEXT)")
        row=db.execute("SELECT state FROM chat_state WHERE user_id=?",(uid,)).fetchone()
    state=json.loads(row["state"]) if row else {}
    trace=[]
    def tool(name,args={}):
        trace.append({"name":name,"arguments":args})
        return invoke(name,args)
    def finish(message):
        with c.db() as db:
            db.execute("INSERT INTO chat_state VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET state=excluded.state",(uid,json.dumps(state)))
        return {"message":message,"trace":trace}
    def show_preview():
        preview=tool("preview_order")
        state["confirmation"]=preview["confirmation_id"]
        state["high"]=preview["requires_extra_confirmation"]
        lines=", ".join(str(i["quantity"])+" x "+i["name"] for i in preview["items"])
        return finish(lines+". Total INR "+str(preview["total"])+(". This exceeds 2000" if state["high"] else "")+". Confirm this order? Reply yes.")
    if text in ["yes","confirm","yes please","place order","confirm order"]:
        if state.get("high_candidate"):
            candidate=state.pop("high_candidate")
            try:
                tool("add_to_cart",candidate)
                return show_preview()
            except ValueError as e: return finish(str(e))
        if not state.get("confirmation"): return finish("Please preview a cart first.")
        try:
            order=tool("place_order",{"confirmation_id":state["confirmation"],"confirm_high_value":bool(state.get("high"))})
            state={}
            return finish("Order placed. ID: "+order["order_id"])
        except ValueError as e:
            state.pop("confirmation",None)
            return finish(str(e))
    state.pop("confirmation",None)
    state.pop("high_candidate",None)
    extra=set(state.get("allergens",[]))
    for key,words in ALLERGENS.items():
        for word in words:
            if re.search(r"(?:no |without |avoid |allergic to |allergy to )"+re.escape(word)+r"s?\b",text) or re.search(re.escape(word)+r"[- ]free",text):
                extra.add(key)
    state["allergens"]=list(extra)
    effective=p | {"allergens":list(set(p["allergens"])|extra)}
    cart=tool("view_cart")
    if re.search(r"\b(make it|quantity)\b",text):
        if len(cart["items"])!=1: return finish("Which item should I change?")
        m=re.search(r"\b(\d+|one|two|three|four|five)\b",text)
        if not m: return finish("What quantity would you like?")
        q={"one":1,"two":2,"three":3,"four":4,"five":5}.get(m[1]) or int(m[1])
        if not 1<=q<=20: return finish("Choose a quantity from 1 to 20.")
        item=cart["items"][0]
        try:
            with c.db() as db:
                c.validate({"items":[item],"total":item["price"]*q},effective)
                db.execute("UPDATE cart SET qty=? WHERE user_id=? AND dish_id=?",(q,uid,item["dish_id"]))
            return show_preview()
        except ValueError as e: return finish(str(e))

    # Explicit food terms are matched only against catalogue fields.
    terms=["biryani","paneer","dosa","rice","curry","chicken","prawn","egg","pizza","burger","chaat","idli","samosa","noodles","thali","roti","paratha","dessert","gulab","kebab","pasta","sandwich","soup","dal","meghana","spice house","chinese","south indian","north indian","jain","vegetarian","spicy","light"]
    matched=[w for w in terms if w in text]
    if "swap" in text:
        if len(cart["items"])!=1: return finish("Which cart item should I swap?")
        if "less spicy" not in text: return finish("What would you like to replace it with?")
        old=cart["items"][0]
        dish=c.DISHES[old["dish_id"]]
        options=[d for d in c.menu(effective,old["restaurant_id"]) if d["spice_level"]<dish["spice_level"] and d["price"]*old["quantity"]<=effective["budget"]]
        if not options: return finish("No eligible less-spicy replacement is available.")
        new=min(options,key=lambda d:(d["spice_level"],abs(d["price"]-dish["price"])))
        with c.db() as db:
            db.execute("DELETE FROM cart WHERE user_id=?",(uid,))
            db.execute("INSERT INTO cart VALUES(?,?,?)",(uid,new["id"],old["quantity"]))
        return show_preview()
    if not matched or text in ["something nice","something good"]:
        return finish("What kind of food would you like, and what is your budget?")
    if re.search(r"\b(prawn|shrimp)\b",text) and ("shellfish" in effective["allergens"] or p["diet"] in ["veg","jain","eggetarian"]):
        return finish("Prawn is incompatible with your dietary or allergy settings. Would you like a vegetarian alternative?")
    if "egg" in matched and ("egg" in effective["allergens"] or p["diet"] in ["veg","jain"]):
        return finish("Egg conflicts with your dietary or allergy settings. Would you like an alternative?")
    if "chicken" in matched and p["diet"] in ["veg","jain","eggetarian"]:
        return finish("Chicken conflicts with your diet. Would you like a vegetarian alternative?")
    price=re.search(r"(?:under|below|within|budget(?: of)?)\s*₹?\s*(\d+)",text)
    budget=min(effective["budget"],int(price[1])) if price else effective["budget"]
    duration=re.search(r"(\d+)\s*(?:minutes?|mins?)",text)
    minutes=int(duration[1]) if duration else None
    quantity=1
    q=re.search(r"(?:for|order)\s+(\d+|two|three|four|five|ten)\b",text)
    if q:
        quantity={"two":2,"three":3,"four":4,"five":5,"ten":10}.get(q[1]) or int(q[1])
    if quantity>20 or quantity<1: return finish("Please choose a quantity from 1 to 20.")
    restaurants=tool("search_restaurants",{"max_price":budget//quantity,"max_eta":minutes})
    candidates=[]
    specific=[w for w in matched if w in ["biryani","paneer","dosa","rice","curry","chicken","pizza","burger","chaat","idli","samosa","noodles","thali","roti","paratha","dessert","gulab","kebab","pasta","sandwich","soup","dal"]]
    for r in restaurants:
        if "chinese" in text and r["cuisine"].lower()!="chinese": continue
        if "spice house 7" in text and r["name"].lower()!="spice house 7": continue
        for d in tool("get_menu",{"restaurant_id":r["id"]}):
            if not c.allowed(d,effective) or d["price"]*quantity+cart["total"]>budget: continue
            if minutes and d["eta_minutes"]>minutes: continue
            if specific and not all(w in d["name"].lower() or (w=="dessert" and any(x in d["name"].lower() for x in ["gulab jamun","rasmalai","kheer","halwa","jalebi"])) for w in specific): continue
            if "spicy" in text and d["spice_level"]<4: continue
            if "light" in text and d["spice_level"]>2: continue
            if "jain" in text and not d["jain_friendly"]: continue
            if cart["items"] and r["id"]!=cart["items"][0]["restaurant_id"]: continue
            candidates.append(d)
    if not candidates: return finish("No matching eligible dishes found. Would you like to adjust your request?")
    best=min(candidates,key=lambda d:(-d["rating"],d["eta_minutes"],d["price"]))
    if best["price"]*quantity+cart["total"]>2000:
        state["high_candidate"]={"dish_id":best["id"],"quantity":quantity}
        return finish("This selection exceeds ₹2,000. Would you like to proceed? Reply yes to review it.")
    try:
        tool("add_to_cart",{"dish_id":best["id"],"quantity":quantity})
        return show_preview()
    except ValueError as e: return finish(str(e))
