from typing import Literal
from pydantic import BaseModel, Field
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
import commerce as c
import json, sqlite3, re

c.init()
app=FastAPI(title="Twiggy Genie")
class Profile(BaseModel):
    diet: Literal["veg","jain","eggetarian","nonveg"]="veg"
    allergens: list[str]=Field(default_factory=list)
    city: str="Bengaluru"
    budget: int=Field(default=500,gt=0,le=100000)
    address: str=""
    lat: float|None=None
    lng: float|None=None
class Signup(BaseModel):
    email: str
    password: str=Field(min_length=8)
    profile: Profile
class Login(BaseModel):
    email: str
    password: str
class Search(BaseModel):
    cuisine: str|None=None
    max_price: int|None=None
    min_rating: float=0
    max_eta: int|None=None
    veg: bool|None=None
class Menu(BaseModel):
    restaurant_id: str
class Add(BaseModel):
    dish_id: str
    quantity: int=Field(default=1,ge=1,le=20)
class Empty(BaseModel): pass
class Place(BaseModel):
    confirmation_id: str
    confirm_high_value: bool=False
class Track(BaseModel):
    order_id: str

TOOLS={"search_restaurants":Search,"get_menu":Menu,"add_to_cart":Add,"view_cart":Empty,"preview_order":Empty,"place_order":Place,"track_order":Track,"cancel_order":Track}
DESCRIPTIONS={
 "search_restaurants":"Find open restaurants matching delivery and price filters.",
 "get_menu":"Get eligible dishes for a restaurant.",
 "add_to_cart":"Add an eligible dish to the user's cart.",
 "view_cart":"Read the current cart.",
 "preview_order":"Preview the cart and obtain a short-lived confirmation ID. Ask the user to confirm before placing.",
 "place_order":"Place an order after explicit user confirmation of the preview.",
 "track_order":"Read the status of an order.",
 "cancel_order":"Cancel an eligible order."}
class Item(BaseModel):
    dish_id:str
    name:str
    quantity:int
    price:int
    restaurant_id:str
class Cart(BaseModel):
    items:list[Item]
    total:int
class Preview(Cart):
    confirmation_id:str
    expires_in:int
    requires_extra_confirmation:bool
class Order(BaseModel):
    order_id:str
    status:str
    total:int
class Status(BaseModel):
    order_id:str
    status:str
    cart:Cart
class Restaurant(BaseModel):
    id:str
    name:str
    city:str
    cuisine:str
    rating:float
    min_price:int
    eta_minutes:int
class Dish(BaseModel):
    id:str
    restaurant_id:str
    name:str
    veg_type:str
    jain_friendly:bool
    spice_level:int
    allergens:list[str]
    price:int
    prep_minutes:int
    rating:float
    eta_minutes:int
OUTPUT={"search_restaurants":list[Restaurant],"get_menu":list[Dish],"add_to_cart":Cart,"view_cart":Cart,"preview_order":Preview,"place_order":Order,"track_order":Status,"cancel_order":Status}
from pydantic import TypeAdapter
class RestaurantsResult(BaseModel):
    items:list[Restaurant]
class MenuResult(BaseModel):
    items:list[Dish]

def auth(authorization):
    try:
        if not authorization or not authorization.startswith("Bearer "): raise ValueError()
        return c.authenticate(authorization[7:])
    except ValueError: raise HTTPException(401,"Bearer token required")

def profile(p):
    if p.city not in c.CENTERS: raise HTTPException(400,"Unsupported city")
    return p.model_dump(exclude_none=True)

@app.post("/api/eval/token")
def eval_token(p:Profile):
    return {"token":c.create_user(profile(p))}
@app.post("/api/signup")
def signup(s:Signup):
    try: return {"token":c.create_user(profile(s.profile),s.email.lower(),s.password)}
    except sqlite3.IntegrityError: raise HTTPException(409,"Email already registered")
@app.post("/api/login")
def login(s:Login):
    try: return {"token":c.login(s.email.lower(),s.password)}
    except ValueError as e: raise HTTPException(401,str(e))
@app.get("/api/profile")
def get_profile(authorization:str|None=Header(None)):
    return auth(authorization)[1]

def call(name,args,identity):
    uid,p=identity
    if name not in TOOLS: raise ValueError("Unknown tool")
    a=TOOLS[name].model_validate(args).model_dump()
    if name=="search_restaurants": return c.search(p,**a)
    if name=="get_menu": return c.menu(p,**a)
    if name=="add_to_cart": return c.add(uid,p,**a)
    if name=="view_cart":
        with c.db() as conn: return c.cart(conn,uid)
    if name=="preview_order": return c.preview(uid,p)
    if name=="place_order": return c.place(uid,p,**a)
    return c.track(uid,a["order_id"],name=="cancel_order")

@app.post("/api/tools/{name}")
def api_tool(name:str,args:dict,authorization:str|None=Header(None)):
    identity=auth(authorization)
    try: return call(name,args,identity)
    except ValueError as e: raise HTTPException(400,str(e))

@app.post("/mcp")
async def mcp(request:Request,authorization:str|None=Header(None)):
    identity=auth(authorization)
    try: msg=await request.json()
    except Exception: return JSONResponse({"jsonrpc":"2.0","id":None,"error":{"code":-32700,"message":"Parse error"}},status_code=400)
    if not isinstance(msg,dict): return JSONResponse({"error":"Invalid request"},status_code=400)
    method=msg.get("method")
    mid=msg.get("id")
    if "id" not in msg: return JSONResponse(None,status_code=202)
    result=None
    error=None
    try:
        if method=="initialize":
            v=msg.get("params",{}).get("protocolVersion")
            result={"protocolVersion":v if v in ["2024-11-05","2025-03-26","2025-06-18","2025-11-25"] else "2025-06-18","capabilities":{"tools":{}},"serverInfo":{"name":"twiggy-genie","version":"1.0.0"}}
        elif method=="ping": result={}
        elif method=="tools/list":
            result={"tools":[{"name":n,"description":DESCRIPTIONS[n],"inputSchema":model.model_json_schema(),"outputSchema":TypeAdapter(OUTPUT[n]).json_schema() if n not in ("search_restaurants","get_menu") else (RestaurantsResult if n=="search_restaurants" else MenuResult).model_json_schema()} for n,model in TOOLS.items()]}
        elif method=="tools/call":
            params=msg.get("params",{})
            try:
                name=params.get("name")
                value=call(name,params.get("arguments",{}),identity)
                structured={"items":value} if isinstance(value,list) else value
                result={"content":[{"type":"text","text":json.dumps(value)}],"structuredContent":structured,"isError":False}
            except (ValueError,TypeError) as e:
                result={"content":[{"type":"text","text":str(e)}],"isError":True}
        else: error={"code":-32601,"message":"Method not found"}
    except Exception:
        error={"code":-32603,"message":"Internal error"}
    payload={"jsonrpc":"2.0","id":mid}
    payload["error" if error else "result"]=error if error else result
    return JSONResponse(payload)

@app.get("/mcp")
def mcp_get(authorization:str|None=Header(None)):
    auth(authorization)
    raise HTTPException(405,"Use POST for stateless streamable HTTP")

import agent
class Chat(BaseModel):
    message:str=Field(min_length=1,max_length=2000)

@app.post("/api/chat")
def chat(body:Chat,authorization:str|None=Header(None)):
    identity=auth(authorization)
    try:
        result=agent.respond(*identity,body.message,lambda n,a:call(n,a,identity))
    except ValueError as e:
        result={"message":str(e),"trace":[]}
    def events():
        yield "data: "+json.dumps({"type":"start"})+"\n\n"
        for t in result["trace"]:
            yield "data: "+json.dumps({"type":"tool",**t})+"\n\n"
        for i in range(0,len(result["message"]),24):
            yield "data: "+json.dumps({"type":"text","text":result["message"][i:i+24]})+"\n\n"
        yield "data: "+json.dumps({"type":"done"})+"\n\n"
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-cache"})

@app.get("/")
def home(): return FileResponse("static/index.html")
app.mount("/static",StaticFiles(directory="static"),name="static")
