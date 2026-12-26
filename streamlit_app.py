import streamlit as st
import commerce as c
import agent
from app import call, Profile, profile

st.set_page_config(page_title="Twiggy Genie",page_icon="🍲",layout="wide")
st.title("🍲 Twiggy Genie")
st.caption("Food ordering assistant · Demo environment")
if "token" not in st.session_state:
    st.session_state.token=c.create_user(profile(Profile()))
    st.session_state.messages=[]

with st.sidebar:
    st.header("Your profile")
    city=st.selectbox("City",list(c.CENTERS))
    diet=st.selectbox("Diet",["veg","jain","eggetarian","nonveg"])
    allergens=st.text_input("Allergens (comma separated)")
    budget=st.number_input("Budget (INR)",min_value=1,max_value=100000,value=500)
    if st.button("Start new profile session"):
        p=profile(Profile(city=city,diet=diet,allergens=[a.strip() for a in allergens.split(",") if a.strip()],budget=budget))
        st.session_state.token=c.create_user(p)
        st.session_state.messages=[]
        st.rerun()
    st.caption("Starting a session creates a new cart.")

identity=c.authenticate(st.session_state.token)
left,right=st.columns([2,1])
with left:
    st.subheader("Chat with Genie")
    for m in st.session_state.messages:
        with st.chat_message(m["role"]):
            st.write(m["text"])
            if m.get("trace"):
                with st.expander("Tool calls"):
                    for t in m["trace"]: st.json(t)
    message=st.chat_input("Ask for food, e.g. spicy vegetarian under 300")
    if message:
        st.session_state.messages.append({"role":"user","text":message})
        try:
            reply=agent.respond(*identity,message,lambda n,a:call(n,a,identity))
            st.session_state.messages.append({"role":"assistant","text":reply["message"],"trace":reply["trace"]})
        except ValueError as e:
            st.session_state.messages.append({"role":"assistant","text":str(e)})
        st.rerun()
with right:
    st.subheader("Live cart")
    cart=call("view_cart",{},identity)
    if not cart["items"]: st.info("Your cart is empty.")
    for item in cart["items"]:
        st.write(f'{item["quantity"]} × {item["name"]} · INR {item["price"]*item["quantity"]}')
    st.metric("Total (INR)",cart["total"])
    st.caption("Reply yes in chat to confirm a preview.")
    st.caption("The remote MCP API runs separately with uvicorn app:app.")
