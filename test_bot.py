import os
import tempfile
import unittest
from bot import Storage,Bot,APIError,parse_items,norm,classify,PRODUCTS

class FakeTelegram:
    def __init__(self):
        self.counter=0; self.panels={}; self.actions=[]
    def call(self,method,**params):
        self.actions.append((method, params))
        if method=="sendMessage":
            self.counter+=1
            self.panels[params["chat_id"],self.counter]=dict(params)
            return {"message_id":self.counter}
        if method=="editMessageText":
            self.panels[params["chat_id"],params["message_id"]]=dict(params)
            return True
        return True

class TestFamily(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=os.path.join(self.tmp.name,"test.db")
        self.db=Storage(self.path)
        self.api=FakeTelegram()
        self.bot=Bot(self.db,self.api,"test_family_code_2026")
        self.bot.username="FamilyTestBot"
    def tearDown(self):
        self.db.db.close()
        self.tmp.cleanup()
    def msg(self,uid,text):
        self.bot.handle({"message":{"chat":{"type":"private","id":uid},"from":{"id":uid,"first_name":f"User{uid}"},"text":text}})
    def click(self,uid,data):
        self.bot.handle({"callback_query":{"id":str(len(self.api.actions)),"from":{"id":uid},"message":{"chat":{"type":"private","id":uid}},"data":data}})
    def join(self):
        self.msg(1,"/start test_family_code_2026")
        self.msg(2,"/join test_family_code_2026")
    def panel(self,uid):
        return self.api.panels[uid,self.db.member(uid)["panel"]]
    def test_parser(self):
        self.assertEqual(parse_items("• Майонез 2 пачки\nХлеб белый, Яйца 10 шт\nМолоко — 1,5 л"),[("Майонез","2 пачки"),("Хлеб белый",""),("Яйца","10 шт"),("Молоко","1,5 л")])
        self.assertEqual(classify("Буряк"),"veg")
        self.assertEqual(classify("Корм для Луны"),"pet")
        self.assertEqual(classify("Майонез"),"pantry")
    def test_access(self):
        self.msg(3,"/start неверный")
        self.msg(3,"Крабовые палочки")
        self.click(3,"buy:1")
        self.assertEqual(len(self.db.members()),0)
        self.join()
        self.msg(3,"/join test_family_code_2026")
        self.assertEqual(len(self.db.members()),2)
        self.assertIsNone(self.db.member(3))
    def test_basket_shared_and_undo(self):
        self.join()
        self.msg(1,"Майонез 2 пачки\nКрабовые палочки\nКартошка\nНаполнитель")
        self.assertEqual(len(self.db.items()),4)
        self.assertIn("Майонез",self.panel(2)["text"])
        self.assertIn("Наполнитель",self.panel(2)["text"])
        item=next(x for x in self.db.items() if x["name"]=="Майонез")
        self.click(2,f"buy:{item['id']}")
        self.assertEqual(len(self.db.items()),3)
        self.assertNotIn("Майонез",self.panel(1)["text"])
        self.assertNotIn("Майонез",self.panel(2)["text"])
        self.click(2,f"buy:{item['id']}") # old button no duplicate action
        self.assertEqual(len(self.db.items(True)),1)
        self.click(1,"hist:0")
        self.assertIn("Майонез",self.panel(1)["text"])
        self.click(1,f"restore:{item['id']}")
        self.assertEqual(len(self.db.items()),4)
        self.assertIn("Майонез",self.panel(2)["text"])
    def test_catalog_search_quantity_and_category(self):
        self.join()
        idx=next(i for i,(_,name) in enumerate(PRODUCTS) if name=="Картошка")
        self.click(1,"cat")
        self.click(1,"c:veg:0")
        self.click(1,f"add:{idx}")
        self.click(1,f"add:{idx}")
        self.assertEqual(len(self.db.items()),1)
        item=self.db.items()[0]
        self.click(1,f"edit:{item['id']}")
        self.click(1,f"qty:{item['id']}")
        self.msg(1,"2 кг")
        self.assertEqual(self.db.one(item['id'])["qty"],"2 кг")
        self.click(1,f"move:{item['id']}:other")
        self.assertEqual(self.db.one(item['id'])["category"],"other")
        self.click(2,"search")
        self.msg(2,"краб")
        self.assertIn("Крабовые палочки",str(self.panel(2)["reply_markup"]))
        self.click(2,"searchadd")
        self.assertEqual(len(self.db.items()),2)
        self.click(1,f"delask:{item['id']}")
        self.assertEqual(len(self.db.items()),2)
        self.click(1,f"delete:{item['id']}")
        self.assertEqual(len(self.db.items()),1)
    def test_favorites_and_persistence(self):
        self.join()
        self.msg(1,"Яйца 10 шт")
        iid=self.db.items()[0]["id"]
        self.click(2,f"buy:{iid}")
        self.click(2,"fav:0")
        self.assertIn("Яйца",str(self.panel(2)["reply_markup"]))
        self.click(2,f"favadd:{iid}")
        self.assertEqual(len(self.db.items()),1)
        self.db.set_offset(123)
        other=Storage(self.path)
        self.assertEqual(len(other.items()),1)
        self.assertEqual(len(other.items(True)),1)
        self.assertEqual(other.offset(),123)
        self.assertEqual(len(other.members()),2)
        other.db.close()
    def test_pagination_and_duplicate_qty(self):
        self.join()
        self.msg(1,"\n".join(f"Продукт номер {chr(65+i)}" for i in range(20)))
        self.assertEqual(len(self.db.items()),20)
        self.assertIn("1/3",str(self.panel(1)["reply_markup"]))
        self.click(1,"list:2")
        self.assertIn("3/3",str(self.panel(1)["reply_markup"]))
        self.msg(2,"хлеб 1 шт\nХлеб 2 шт")
        self.assertEqual(len(self.db.items()),21)
        self.assertEqual(next(x for x in self.db.items() if norm(x["name"])=="хлеб")["qty"],"2 шт")
    def test_no_group_data_and_stale_restore(self):
        self.join()
        self.bot.handle({"message":{"chat":{"type":"group","id":-111},"from":{"id":1},"text":"Молоко"}})
        self.assertEqual(len(self.db.items()),0)
        self.msg(1,"Хлеб")
        iid=self.db.items()[0]["id"]
        self.click(1,f"buy:{iid}")
        self.msg(2,"Хлеб")
        self.click(1,f"restore:{iid}")
        self.assertEqual(len(self.db.items()),1)
        self.assertEqual(len(self.db.items(True)),1)
if __name__=="__main__": unittest.main(verbosity=2)
