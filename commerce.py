import json, math, sqlite3, secrets, hashlib, hmac, time, os
from pathlib import Path
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "twiggy_genie_v1"
RESTAURANTS = {r["id"]: r for r in json.loads((DATA / "restaurants.json").read_text(encoding="utf-8-sig"))}
DISHES = {d["id"]: d for d in json.loads((DATA / "dishes.json").read_text(encoding="utf-8-sig"))}
CENTERS = {"Bengaluru":(12.9716,77.5946),"Mumbai":(19.076,72.8777),"Delhi":(28.6139,77.209),"Hyderabad":(17.385,78.4867),"Chennai":(13.0827,80.2707),"Pune":(18.5204,73.8567)}

@contextmanager
def db():
    c = sqlite3.connect(os.environ.get("TWIGGY_DB", str(ROOT / "twiggy.db")), timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    try:
        yield c
        c.commit()
    except:
        c.rollback()
        raise
    finally:
        c.close()

def init():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, password TEXT, token TEXT UNIQUE, profile TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS cart(user_id INTEGER REFERENCES users(id), dish_id TEXT, qty INTEGER CHECK(qty>0), PRIMARY KEY(user_id,dish_id));
        CREATE TABLE IF NOT EXISTS previews(id TEXT PRIMARY KEY, user_id INTEGER REFERENCES users(id), snapshot TEXT, expires REAL, used INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, user_id INTEGER REFERENCES users(id), snapshot TEXT, created REAL, cancelled INTEGER DEFAULT 0);
        """)

def create_user(profile, email=None, password=None):
    token = secrets.token_urlsafe(32)
    hashed = None
    if password:
        salt = secrets.token_hex(16)
        hashed = salt + ":" + hashlib.pbkdf2_hmac("sha256",password.encode(),salt.encode(),600000).hex()
    with db() as c:
        c.execute("INSERT INTO users(email,password,token,profile) VALUES(?,?,?,?)",(email,hashed,token,json.dumps(profile)))
    return token

def login(email,password):
    with db() as c:
        u = c.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
    if not u or not u["password"]: raise ValueError("Invalid credentials")
    salt, digest = u["password"].split(":")
    if not hmac.compare_digest(digest,hashlib.pbkdf2_hmac("sha256",password.encode(),salt.encode(),600000).hex()): raise ValueError("Invalid credentials")
    return u["token"]

def authenticate(token):
    with db() as c:
        u = c.execute("SELECT id,profile FROM users WHERE token=?",(token,)).fetchone()
    if not u: raise ValueError("Authentication required")
    return u["id"],json.loads(u["profile"])

def eta(r,d,p):
    lat,lon = CENTERS.get(p["city"],(0,0))
    lat,lon = p.get("lat",lat),p.get("lng",lon)
    a,b = math.radians(lat),math.radians(r["lat"])
    h = math.sin((b-a)/2)**2 + math.cos(a)*math.cos(b)*math.sin(math.radians(r["lng"]-lon)/2)**2
    km = 6371*2*math.asin(min(1,math.sqrt(h)))
    return d["prep_minutes"] + math.ceil(km*60/18)

def allowed(d,p):
    diet = p["diet"]
    if diet == "veg" and d["veg_type"] != "veg": return False
    if diet == "jain" and (d["veg_type"] != "veg" or not d["jain_friendly"]): return False
    if diet == "eggetarian" and d["veg_type"] == "nonveg": return False
    def norm(s): return s.lower().replace(" ","_").rstrip("s")
    return not ({norm(x) for x in d["allergens"]} & {norm(x) for x in p["allergens"]})

def search(p, cuisine=None, max_price=None, min_rating=0, max_eta=None, veg=None):
    out=[]
    for r in RESTAURANTS.values():
        if r["city"].lower()!=p["city"].lower() or not r["is_open"]: continue
        if cuisine and cuisine.lower() not in r["cuisine"].lower(): continue
        if r["rating"]<min_rating: continue
        ds=[d for d in DISHES.values() if d["restaurant_id"]==r["id"] and allowed(d,p) and (max_price is None or d["price"]<=max_price) and (max_eta is None or eta(r,d,p)<=max_eta) and (veg is None or (d["veg_type"]=="veg")==veg)]
        if ds: out.append({k:r[k] for k in ("id","name","city","cuisine","rating")} | {"min_price":min(d["price"] for d in ds),"eta_minutes":min(eta(r,d,p) for d in ds)})
    return sorted(out,key=lambda r:(r["eta_minutes"],-r["rating"]))

def menu(p,restaurant_id):
    r=RESTAURANTS.get(restaurant_id)
    if not r or r["city"].lower()!=p["city"].lower(): raise ValueError("Restaurant unavailable")
    return [d | {"eta_minutes":eta(r,d,p)} for d in DISHES.values() if d["restaurant_id"]==restaurant_id and allowed(d,p)]

def cart(c,uid):
    items=[{"dish_id":row["dish_id"],"name":DISHES[row["dish_id"]]["name"],"quantity":row["qty"],"price":DISHES[row["dish_id"]]["price"],"restaurant_id":DISHES[row["dish_id"]]["restaurant_id"]} for row in c.execute("SELECT * FROM cart WHERE user_id=? ORDER BY dish_id",(uid,))]
    return {"items":items,"total":sum(i["price"]*i["quantity"] for i in items)}

def add(uid,p,dish_id,quantity=1):
    d=DISHES.get(dish_id)
    if not d or not allowed(d,p): raise ValueError("Dish violates dietary or allergen constraints")
    r=RESTAURANTS[d["restaurant_id"]]
    if not r["is_open"] or r["city"].lower()!=p["city"].lower(): raise ValueError("Restaurant unavailable")
    if not 1<=quantity<=20: raise ValueError("Quantity must be 1–20")
    with db() as c:
        old=cart(c,uid)
        if any(i["restaurant_id"]!=r["id"] for i in old["items"]): raise ValueError("Cart must contain one restaurant")
        if old["total"]+d["price"]*quantity>p["budget"]: raise ValueError("Budget exceeded")
        c.execute("INSERT INTO cart VALUES(?,?,?) ON CONFLICT(user_id,dish_id) DO UPDATE SET qty=qty+excluded.qty",(uid,dish_id,quantity))
        return cart(c,uid)

def preview(uid,p):
    with db() as c:
        s=cart(c,uid)
        if not s["items"]: raise ValueError("Cart is empty")
        validate(s,p)
        key=secrets.token_urlsafe(24)
        c.execute("INSERT INTO previews(id,user_id,snapshot,expires) VALUES(?,?,?,?)",(key,uid,json.dumps(s,sort_keys=True),time.time()+300))
        return s | {"confirmation_id":key,"expires_in":300,"requires_extra_confirmation":s["total"]>2000}

def validate(s,p):
    if s["total"]>p["budget"]: raise ValueError("Budget exceeded")
    for i in s["items"]:
        d=DISHES[i["dish_id"]]
        if not allowed(d,p) or not RESTAURANTS[d["restaurant_id"]]["is_open"]: raise ValueError("Cart no longer eligible")

def place(uid,p,confirmation_id,confirm_high_value=False):
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT * FROM previews WHERE id=? AND user_id=?",(confirmation_id,uid)).fetchone()
        s=cart(c,uid)
        if not row or row["used"] or row["expires"]<time.time() or row["snapshot"]!=json.dumps(s,sort_keys=True): raise ValueError("Invalid or expired confirmation; preview again")
        validate(s,p)
        if s["total"]>2000 and not confirm_high_value: raise ValueError("Explicit additional confirmation required")
        oid=secrets.token_hex(8)
        c.execute("INSERT INTO orders(id,user_id,snapshot,created) VALUES(?,?,?,?)",(oid,uid,json.dumps(s),time.time()))
        c.execute("UPDATE previews SET used=1 WHERE id=?",(confirmation_id,))
        c.execute("DELETE FROM cart WHERE user_id=?",(uid,))
        return {"order_id":oid,"status":"PLACED","total":s["total"]}

def track(uid,order_id,cancel=False):
    with db() as c:
        r=c.execute("SELECT * FROM orders WHERE id=? AND user_id=?",(order_id,uid)).fetchone()
        if not r: raise ValueError("Order not found")
        elapsed=time.time()-r["created"]
        states=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"]
        idx=min(4,int(elapsed//15))
        if cancel:
            if idx>=3: raise ValueError("Order cannot be cancelled now")
            c.execute("UPDATE orders SET cancelled=1 WHERE id=?",(order_id,))
        return {"order_id":order_id,"status":"CANCELLED" if cancel or r["cancelled"] else states[idx],"cart":json.loads(r["snapshot"])}
