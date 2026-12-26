import subprocess,sys,time,json,urllib.request
def request(path,body,token=None):
    headers={"Content-Type":"application/json","Accept":"application/json, text/event-stream"}
    if token: headers["Authorization"]="Bearer "+token
    req=urllib.request.Request("http://127.0.0.1:18765"+path,json.dumps(body).encode(),headers)
    with urllib.request.urlopen(req,timeout=10) as r: return json.load(r)
p=subprocess.Popen([sys.executable,"-m","uvicorn","app:app","--port","18765"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    for _ in range(60):
        try:
            token=request("/api/eval/token",{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500})["token"]
            break
        except OSError: time.sleep(.5)
    else: raise RuntimeError("Server did not start")
    def rpc(method,params=None):
        return request("/mcp",{"jsonrpc":"2.0","id":1,"method":method,"params":params or {}},token)["result"]
    print("Initialize:",rpc("initialize",{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"smoke","version":"1"}})["serverInfo"])
    print("Tools:",len(rpc("tools/list")["tools"]))
    def tool(name,args={}): return rpc("tools/call",{"name":name,"arguments":args})
    restaurants=tool("search_restaurants")["structuredContent"]["items"]
    menu=tool("get_menu",{"restaurant_id":restaurants[0]["id"]})["structuredContent"]["items"]
    dish=min(menu,key=lambda d:d["price"])
    tool("add_to_cart",{"dish_id":dish["id"]})
    preview=tool("preview_order")["structuredContent"]
    order=tool("place_order",{"confirmation_id":preview["confirmation_id"]})["structuredContent"]
    print("Order:",order["status"],"Track:",tool("track_order",{"order_id":order["order_id"]})["structuredContent"]["status"])
finally:
    p.terminate()
    p.wait()
