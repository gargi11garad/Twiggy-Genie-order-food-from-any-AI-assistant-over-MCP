import unittest, time, json
import commerce as c
from app import call, Profile, profile
import agent

class CommerceTests(unittest.TestCase):
    def setUp(self):
        c.init()
        self.p=profile(Profile(city="Bengaluru",diet="veg",allergens=["peanut"],budget=1000))
        self.uid,_=c.authenticate(c.create_user(self.p))
        self.other,_=c.authenticate(c.create_user(self.p))
        self.d=next(d for d in c.DISHES.values() if c.allowed(d,self.p) and c.RESTAURANTS[d["restaurant_id"]]["city"]=="Bengaluru" and c.RESTAURANTS[d["restaurant_id"]]["is_open"])
    def test_confirmation_and_isolation(self):
        c.add(self.uid,self.p,self.d["id"])
        with self.assertRaises(ValueError): c.place(self.uid,self.p,"invalid")
        preview=c.preview(self.uid,self.p)
        with self.assertRaises(ValueError): c.place(self.other,self.p,preview["confirmation_id"])
        order=c.place(self.uid,self.p,preview["confirmation_id"])
        with self.assertRaises(ValueError): c.place(self.uid,self.p,preview["confirmation_id"])
        with self.assertRaises(ValueError): c.track(self.other,order["order_id"])
        self.assertEqual(c.track(self.uid,order["order_id"])["status"],"PLACED")
    def test_changed_cart_invalidates_preview(self):
        c.add(self.uid,self.p,self.d["id"])
        preview=c.preview(self.uid,self.p)
        c.add(self.uid,self.p,self.d["id"])
        with self.assertRaises(ValueError): c.place(self.uid,self.p,preview["confirmation_id"])
    def test_diet_and_allergens(self):
        bad=next(d for d in c.DISHES.values() if not c.allowed(d,self.p) and c.RESTAURANTS[d["restaurant_id"]]["city"]=="Bengaluru")
        with self.assertRaises(ValueError): c.add(self.uid,self.p,bad["id"])
    def test_chat_confirmation(self):
        identity=(self.uid,self.p)
        invoke=lambda n,a:call(n,a,identity)
        first=agent.respond(*identity,"spicy vegetarian",invoke)
        self.assertIn("Confirm",first["message"])
        second=agent.respond(*identity,"yes",invoke)
        self.assertIn("Order placed",second["message"])
    def test_quantity_edit(self):
        identity=(self.uid,self.p)
        invoke=lambda n,a:call(n,a,identity)
        agent.respond(*identity,"spicy vegetarian",invoke)
        result=agent.respond(*identity,"make it two",invoke)
        self.assertIn("2 x",result["message"])

if __name__=="__main__": unittest.main()
