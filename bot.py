#!/usr/bin/env python3
"""Private shared Telegram grocery list. Python 3.11+, no third-party packages."""
import hmac
import html
import json
import logging
import os
import re
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path

LOG = logging.getLogger("family-shopping")
PAGE = 30
GROUPS = [
    ("veg", "🥦 Овощи и зелень", "Картошка|Морковь|Лук|Лук зелёный|Чеснок|Помидоры|Огурцы|Перец|Свёкла|Капуста|Брокколи|Цветная капуста|Салат|Авокадо|Грибы|Кабачки|Баклажаны|Зелень"),
    ("fruit", "🍎 Фрукты и ягоды", "Яблоки|Бананы|Апельсины|Мандарины|Груши|Виноград|Клубника|Малина|Черника|Лимон|Киви|Ананас|Манго"),
    ("meat", "🥩 Мясо и рыба", "Курица|Куриные ноги|Куриное филе|Утка|Говядина|Свинина|Фарш|Мясо для супа|Колбаса|Сосиски|Ветчина|Селёдка|Лосось|Крабовые палочки|Креветки"),
    ("milk", "🥛 Молочка и яйца", "Молоко|Молоко без лактозы|Яйца|Масло сливочное|Йогурты|Кефир|Айран|Сыр|Творог|Сметана|Сливки|Моцарелла"),
    ("bread", "🥖 Хлеб и выпечка", "Хлеб белый|Хлеб чёрный|Багет|Тосты|Булочки для бургеров|Лаваш|Круассаны"),
    ("pantry", "🍝 Бакалея и консервы", "Рис|Гречка|Макароны|Овсянка|Мука|Сахар|Соль|Пшеница|Масло растительное|Оливковое масло|Майонез|Кетчуп|Горчица|Кукуруза|Горошек|Фасоль|Тунец консервированный|Специи|Оливки"),
    ("snacks", "🍫 Перекусы и сладости", "Печенье|Шоколад|Чипсы|Орехи|Мороженое|Конфеты|Сухарики|Закуски"),
    ("drink", "🥤 Напитки", "Вода|Минералка|Сок|Чай|Кофе|Кола|Розовая вода|Пиво|Джин|Вино"),
    ("frozen", "🧊 Заморозка", "Пельмени|Замороженные овощи|Замороженные ягоды|Картофель фри|Пицца"),
    ("home", "🧽 Для дома", "Туалетная бумага|Бумажные полотенца|Моющее средство|Порошок для стирки|Таблетки для посудомойки|Губки|Пакеты для мусора|Мыло|Шампунь|Зубная паста"),
    ("pet", "🐱 Для Луны и питомцев", "Корм для Луны|Влажный корм для котёнка|Сухой корм для котёнка|Наполнитель|Лакомства для котёнка"),
    ("other", "📦 Другое", "")
]
CAT = {key: title for key, title, _ in GROUPS}
PRODUCTS = [(key, name) for key, _, names in GROUPS for name in names.split("|") if name]
ALIASES = {
    "картофель":"veg", "буряк":"veg","бурак":"veg", "свекла":"veg","салат":"veg",
    "яблоко":"fruit","фрукты":"fruit","овощи":"veg",
    "стегна":"meat","бедра":"meat","рыба":"meat","мясо":"meat","куриные":"meat","свиные":"meat",
    "масло":"pantry","олия":"pantry","олiя":"pantry","олія":"pantry", "крупа":"pantry",
    "хлеб":"bread","булки":"bread","багет":"bread",
    "йогурт":"milk","молочка":"milk","молоко":"milk","яйцо":"milk",
    "корм":"pet","наполнитель":"pet","луна":"pet","кошачий":"pet",
    "минеральная":"drink","минералка":"drink",
}
def norm(s):
    return " ".join(s.casefold().replace("ё","е").split())

def classify(name):
    n = norm(name)
    for group, product in PRODUCTS:
        if n == norm(product):
            return group
    for word in sorted(ALIASES, key=len, reverse=True):
        if re.search(r"(?<!\w)" + re.escape(norm(word)) + r"(?!\w)", n):
            return ALIASES[word]
    for group, product in sorted(PRODUCTS,key=lambda x: -len(x[1])):
        p = norm(product)
        if re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", n):
            return group
    return "other"

# Product-specific icons. Catalog entries have exact matches; free-form
# shopping notes use word prefixes, then fall back to their category.
ICON_GROUPS = {
    "veg": "🥔 🥕 🧅 🧅 🧄 🍅 🥒 🫑 🥬 🥬 🥦 🥦 🥗 🥑 🍄 🥒 🍆 🌿",
    "fruit": "🍎 🍌 🍊 🍊 🍐 🍇 🍓 🫐 🫐 🍋 🥝 🍍 🥭",
    "meat": "🍗 🍗 🍗 🦆 🥩 🥩 🥩 🍖 🌭 🌭 🍖 🐟 🐟 🦀 🍤",
    "milk": "🥛 🥛 🥚 🧈 🥛 🥛 🥛 🧀 🧀 🥛 🥛 🧀",
    "bread": "🍞 🍞 🥖 🍞 🍔 🫓 🥐",
    "pantry": "🍚 🌾 🍝 🌾 🌾 🧂 🧂 🌾 🫗 🫒 🥫 🍅 🟡 🌽 🫛 🫘 🐟 🌶️ 🫒",
    "snacks": "🍪 🍫 🍟 🥜 🍦 🍬 🥨 🥨",
    "drink": "💧 💧 🧃 🍵 ☕ 🥤 🌹 🍺 🍸 🍷",
    "frozen": "🥟 🥦 🫐 🍟 🍕",
    "home": "🧻 🧻 🧴 🧺 🫧 🧽 🗑️ 🧼 🧴 🪥",
    "pet": "🐱 🐱 🐱 🐾 🐱",
}
EXACT_ICONS = {}
for group, _, names in GROUPS:
    if group not in ICON_GROUPS:
        continue
    products = names.split("|")
    icons = ICON_GROUPS[group].split()
    assert len(products) == len(icons), group
    EXACT_ICONS.update((norm(product), icon) for product, icon in zip(products, icons))

# Most specific words first; no dependence on AI, paid API, or internet.
ICON_RULES = [
    ("🎁", "подар"),
    ("🐱", "луна|лун|корм|котен|кош"),
    ("🐾", "наполнител"),
    ("🪥", "зуб"),
    ("🦀", "краб"),
    ("🍤", "кревет"),
    ("🍔", "бургер"),
    ("🍟", "картофель фри|фри|чипс"),
    ("🍅", "помидор|томат|кетчуп"),
    ("🥒", "огур|кабач"),
    ("🥔", "картош|картоф"),
    ("🥕", "морков"),
    ("🧅", "лук"),
    ("🧄", "чеснок"),
    ("🌽", "кукуруз"),
    ("🫑", "перец"),
    ("🥦", "броккол|цветная капуст"),
    ("🥬", "буряк|бурак|свекл|капуст"),
    ("🥗", "овощ|салат"),
    ("🥑", "авокад"),
    ("🍄", "гриб"),
    ("🍆", "баклажан"),
    ("🌿", "зелен"),
    ("🍎", "фрукт|яблок"),
    ("🍌", "банан"),
    ("🍊", "апельс|мандар"),
    ("🍐", "груш"),
    ("🍇", "виноград"),
    ("🍓", "клубник|земляник"),
    ("🫐", "ягод|малин|черник"),
    ("🍋", "лимон"),
    ("🥝", "киви"),
    ("🍍", "ананас"),
    ("🥭", "манго"),
    ("🍗", "куриц|курин|стегн|бедра|бедро"),
    ("🦆", "утка|утин"),
    ("🥩", "говядин|свинин|фарш|мяс"),
    ("🐟", "селед|селедк|рыб|лосос|тунц"),
    ("🌭", "колбас|сосиск"),
    ("🍖", "ветчин|рульк"),
    ("🥚", "яйц"),
    ("🧀", "сыр|творог|моцарел"),
    ("🧈", "сливочное масл"),
    ("🥛", "молок|йогур|кефир|айран|сметан|сливк"),
    ("🥖", "багет"),
    ("🥐", "круас"),
    ("🍞", "хлеб|тост|булоч|булк"),
    ("🫓", "лаваш"),
    ("🫗", "оли[яию]|олія|оливковое масл|растительное масл|масл"),
    ("🍝", "макарон|паст"),
    ("🍚", "рис"),
    ("🌾", "гречк|овсян|мука|пшениц|круп"),
    ("🧂", "соль|сахар"),
    ("🥫", "майонез|консерв"),
    ("🫒", "оливк"),
    ("🫛", "горош"),
    ("🫘", "фасол"),
    ("🌶️", "спец"),
    ("🍪", "печень"),
    ("🍫", "шоколад"),
    ("🥜", "орех"),
    ("🍦", "морожен"),
    ("🍬", "конфет|сладост"),
    ("🥨", "закуск|сухар"),
    ("🍸", "джин|водк|коктейл"),
    ("🍷", "вин[оа]"),
    ("🍺", "пив"),
    ("🥤", "фант|кола|газиров|лимонад"),
    ("🧃", "сок"),
    ("☕", "кофе"),
    ("🍵", "чай"),
    ("💧", "вода|воды|минерал|жиж"),
    ("🥟", "пельмен"),
    ("🍕", "пицц"),
    ("🧻", "туалетн|бумажн"),
    ("🧴", "моющ|шампун|гель"),
    ("🧺", "порош|стирк"),
    ("🧽", "губк"),
    ("🧼", "мыл"),
    ("🗑️", "мусор"),
]
ICON_RULES = [(icon, re.compile(r"(?<!\w)(?:" + pattern + r")")) for icon, pattern in ICON_RULES]
def product_icon(name, category=None):
    n = norm(name)
    if n in EXACT_ICONS:
        return EXACT_ICONS[n]
    for icon, pattern in ICON_RULES:
        if pattern.search(n):
            return icon
    return CAT.get(category or classify(name), "🛍").split()[0] if (category or classify(name)) != "other" else "🛍"

def decorated_name(name, category=None):
    return product_icon(name, category) + " " + name

def decorated_label(r):
    return decorated_name(label(r), r["category"])

def parse_items(text):
    """Supports one product per line, commas, and quantities like 'Майонез 2 пачки'."""
    # Do not split decimals written with a comma.
    parts = re.split(r"\n|;|,(?!\d)", text[:8000])
    result = []
    for p in parts[:60]:
        p = re.sub(r"^\s*(?:[-•✅☐☑]+|\d+[.)])\s*", "", p).strip()
        if not p:
            continue
        name, qty = p, ""
        if " — " in p:
            name, qty = p.split(" — ", 1)
        elif " - " in p:
            name, qty = p.split(" - ", 1)
        else:
            m = re.fullmatch(r"(.+?)\s+(\d+(?:[.,]\d+)?\s*(?:кг|г|гр|л|мл|шт\.?|пач\w*|уп\w*|бут\w*|бан\w*|пак\w*|короб\w*|хлеб\w*|кус\w*)?)", p, re.I)
            if m:
                name, qty = m.groups()
        name, qty = name.strip()[:90], qty.strip()[:36]
        if name:
            result.append((name[0].upper()+name[1:], qty))
    return result

def clean(s):
    return html.escape(str(s), quote=False)

def button(label, data):
    assert len(data.encode()) <= 64
    return {"text": label[:105], "callback_data": data}

def label(r):
    return r["name"] + (" · " + r["qty"] if r["qty"] else "")

class Storage:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS member(
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, panel INTEGER, view TEXT DEFAULT 'list:0'
        );
        CREATE TABLE IF NOT EXISTS items(
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, key TEXT NOT NULL, qty TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL, added_by INTEGER NOT NULL, added_at INTEGER NOT NULL,
            bought_at INTEGER, bought_by INTEGER, deleted INTEGER NOT NULL DEFAULT 0
        );
        CREATE UNIQUE INDEX IF NOT EXISTS active_name ON items(key) WHERE bought_at IS NULL AND deleted=0;
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, val TEXT NOT NULL);
        """)
        self.db.commit()
    def members(self):
        return self.db.execute("SELECT * FROM member ORDER BY id").fetchall()
    def member(self, uid):
        return self.db.execute("SELECT * FROM member WHERE id=?", (uid,)).fetchone()
    def join(self, uid, name):
        if self.member(uid): return True
        if len(self.members())>=2: return False
        with self.db:
            self.db.execute("INSERT INTO member(id,name) VALUES (?,?)",(uid,name[:60]))
        return True
    def panel(self, uid, mid, view):
        with self.db:
            self.db.execute("UPDATE member SET panel=?,view=? WHERE id=?",(mid,view,uid))
    def items(self, bought=False):
        if bought:
            return self.db.execute("SELECT * FROM items WHERE bought_at IS NOT NULL AND deleted=0 ORDER BY bought_at DESC,id DESC").fetchall()
        rows = self.db.execute("SELECT * FROM items WHERE bought_at IS NULL AND deleted=0 ORDER BY added_at,id").fetchall()
        return rows
    def one(self, iid):
        return self.db.execute("SELECT * FROM items WHERE id=? AND deleted=0",(iid,)).fetchone()
    def add(self, name, qty, uid, category=None):
        key = norm(name)
        row = self.db.execute("SELECT id,qty FROM items WHERE key=? AND bought_at IS NULL AND deleted=0",(key,)).fetchone()
        with self.db:
            if row:
                if qty and qty != row["qty"]:
                    self.db.execute("UPDATE items SET qty=? WHERE id=?",(qty,row["id"]))
                    return "updated"
                return "exists"
            self.db.execute("INSERT INTO items(name,key,qty,category,added_by,added_at) VALUES (?,?,?,?,?,?)",(name,key,qty,category or classify(name),uid,int(time.time())))
        return "added"
    def buy(self,iid,uid):
        with self.db:
            cur=self.db.execute("UPDATE items SET bought_at=?,bought_by=? WHERE id=? AND bought_at IS NULL AND deleted=0",(int(time.time()),uid,iid))
        return cur.rowcount>0
    def restore(self,iid):
        row=self.one(iid)
        if not row or row["bought_at"] is None: return False
        if any(x["key"]==row["key"] for x in self.items()): return False
        with self.db:
            self.db.execute("UPDATE items SET bought_at=NULL,bought_by=NULL WHERE id=? AND bought_at IS NOT NULL",(iid,))
        return True
    def delete(self,iid):
        with self.db:
            cur=self.db.execute("UPDATE items SET deleted=1 WHERE id=? AND bought_at IS NULL AND deleted=0",(iid,))
        return cur.rowcount>0
    def edit(self,iid,quantity=None,category=None):
        row=self.one(iid)
        if not row or row["bought_at"] is not None: return False
        with self.db:
            self.db.execute("UPDATE items SET qty=?,category=? WHERE id=?",(row["qty"] if quantity is None else quantity,row["category"] if category is None else category,iid))
        return True
    def frequent(self):
        return self.db.execute("SELECT MAX(id) id, name,category,COUNT(*) n FROM items WHERE bought_at IS NOT NULL AND deleted=0 GROUP BY key ORDER BY n DESC,MAX(bought_at) DESC LIMIT 25").fetchall()
    def offset(self):
        row=self.db.execute("SELECT val FROM settings WHERE key='offset'").fetchone()
        return int(row["val"]) if row else 0
    def set_offset(self,offset):
        with self.db:
            self.db.execute("INSERT INTO settings(key,val) VALUES('offset',?) ON CONFLICT(key) DO UPDATE SET val=excluded.val",(str(offset),))

class APIError(Exception): pass

class API:
    def __init__(self,token):
        self.base=f"https://api.telegram.org/bot{token}/"
    def call(self, method, **params):
        req=urllib.request.Request(self.base+method, data=json.dumps(params,ensure_ascii=False).encode(),headers={"Content-Type":"application/json"})
        try:
            with urllib.request.urlopen(req,timeout=45) as res:
                data=json.load(res)
        except urllib.error.HTTPError as e:
            try: desc=json.load(e).get("description","HTTP error")
            except Exception: desc="HTTP error"
            raise APIError(f"{e.code}: {desc}") from None
        except (urllib.error.URLError,TimeoutError,OSError) as e:
            raise APIError("Network unavailable") from None
        if not data.get("ok"):
            raise APIError(data.get("description","Telegram error"))
        return data.get("result")

class Bot:
    def __init__(self,storage,api,code):
        self.s,self.api,self.code=storage,api,code
        self.modes={}
        self.searches={}
        self.username=""
    def send(self,uid,text,keyboard=None):
        params={"chat_id":uid,"text":text,"parse_mode":"HTML"}
        if keyboard: params["reply_markup"]={"inline_keyboard":keyboard}
        return self.api.call("sendMessage",**params)
    def answer(self,cq,text=""):
        try: self.api.call("answerCallbackQuery",callback_query_id=cq,text=text[:175])
        except APIError: pass
    def footer(self):
        return [[button("🛒 Список","list:0"),button("🛍 Добавить","cat")],
                [button("↩️ Куплено","hist:0")]]
    def page(self,rows,p,base,keyboard):
        pages=max(1,(len(rows)+PAGE-1)//PAGE)
        p=min(max(p,0),pages-1)
        if pages>1:
            nav=[]
            if p: nav.append(button("‹ Назад",f"{base}:{p-1}"))
            nav.append(button(f"{p+1}/{pages}","noop"))
            if p+1<pages: nav.append(button("Вперёд ›",f"{base}:{p+1}"))
            keyboard.append(nav)
        return rows[p*PAGE:(p+1)*PAGE],p,pages
    def render(self,uid,view):
        bits=view.split(":"); kind=bits[0]
        try: p=int(bits[-1]) if len(bits)>1 else 0
        except ValueError: p=0
        active=self.s.items()
        existing={x["key"] for x in active}
        keyboard=[]
        if kind=="list":
            subset,p,pages=self.page(active,p,"list",keyboard)
            pager=keyboard
            keyboard=[]
            for x in subset:
                keyboard.append([button(decorated_label(x),f"buy:{x['id']}")])
            if not active:
                text="<b>💚 Всё купили!</b>\nНапиши продукты или выбери из каталога."
            else:
                text=f"<b>🛍 Наши покупки · {len(active)}</b>\nПоложили в корзину? Нажми на товар.\nДобавить — просто напиши ❤️"
            return text,keyboard+pager+[[button("➕ Каталог","cat"),button("↩️ Куплено","hist:0")]],f"list:{p}"
        if kind=="cat":
            keyboard=[[button("‹ Список","list:0"),button("⭐ Частые","fav:0")]]
            for i in range(0,len(GROUPS),2):
                keyboard.append([button(t,f"c:{k}:0") for k,t,_ in GROUPS[i:i+2] if k!="other"])
            keyboard=[row for row in keyboard if row]
            return "<b>🛍 Выбери продукты</b>\nИли напиши их сообщением.",keyboard,"cat"
        if kind=="c":
            cat=bits[1]
            rows=[(idx,name) for idx,(key,name) in enumerate(PRODUCTS) if key==cat]
            subset,p,_=self.page(rows,p,f"c:{cat}",keyboard)
            pager=keyboard; keyboard=[[button("‹ Каталог","cat"),button(f"Список ({len(active)})","list:0")]]
            for idx,name in subset:
                keyboard.append([button(("✓ " if norm(name) in existing else "＋ ")+decorated_name(name),f"add:{idx}")])
            return f"<b>{clean(CAT.get(cat,CAT['other']))}</b>\nНажимай, чтобы добавить товары.",keyboard+pager,f"c:{cat}:{p}"
        if kind in ("hist","fav"):
            rows=self.s.items(True) if kind=="hist" else self.s.frequent()
            subset,p,_=self.page(rows,p,kind,keyboard)
            pager=keyboard
            keyboard=[[button("‹ Список","list:0"),button("➕ Каталог","cat")]]
            lines=["<b>↩️ Куплено</b>" if kind=="hist" else "<b>⭐ Частые покупки</b>"]
            if not subset: lines.append("Пока пусто.")
            elif kind=="hist":
                lines.append("Нажми на товар, чтобы вернуть его в список.")
                for x in subset:
                    keyboard.append([button("↩️ "+decorated_label(x),f"restore:{x['id']}")])
            else:
                lines.append("Нажми на товар, чтобы добавить его снова.")
                for x in subset:
                    keyboard.append([button(("✓ " if norm(x["name"]) in existing else "＋ ")+decorated_name(x["name"],x["category"]),f"favadd:{x['id']}")])
            return "\n".join(lines),keyboard+pager,f"{kind}:{p}"
        if kind=="manage":
            subset,p,_=self.page(active,p,"manage",keyboard)
            pager=keyboard
            keys=[[button("‹ Список","list:0")]]
            for x in subset: keys.append([button("✏️ "+label(x),f"edit:{x['id']}")])
            return "<b>Изменить или удалить товар</b>",keys+pager,f"manage:{p}"
        if kind=="edit":
            x=self.s.one(p)
            if not x or x["bought_at"] is not None: return self.render(uid,"list:0")
            msg=f"<b>✏️ {clean(x['name'])}</b>\nКоличество: {clean(x['qty'] or 'не указано')}\nКатегория: {clean(CAT.get(x['category'],CAT['other']))}"
            keyboard=[[button("🔢 Количество",f"qty:{p}"),button("🗂 Категория",f"setcat:{p}")],
                      [button("✅ Куплено",f"buy:{p}"),button("🗑 Удалить",f"delask:{p}")]]
            return msg,keyboard+self.footer(),f"edit:{p}"
        if kind=="setcat":
            for key,title,_ in GROUPS:
                keyboard.append([button(title,f"move:{p}:{key}")])
            return "<b>Выбери категорию продукта</b>", keyboard+[[button("‹ Назад",f"edit:{p}")]],view
        if kind=="delask":
            x=self.s.one(p)
            if not x: return self.render(uid,"list:0")
            return f"Удалить <b>{clean(label(x))}</b> из списка?",[[button("🗑 Да",f"delete:{p}"),button("Отмена",f"edit:{p}")]],view
        if kind=="searchresult":
            query,matches=self.searches.get(uid,("",[]))
            lines=[f"<b>🔎 Результат: {clean(query)}</b>"]
            for idx,name in matches[:20]:
                keyboard.append([button(("✓ " if norm(name) in existing else "＋ ")+decorated_name(name),f"add:{idx}")])
            keyboard.append([button("＋ Добавить как написано","searchadd")])
            return "\n".join(lines),keyboard+self.footer(),view
        return self.render(uid,"list:0")
    def show(self,uid,view=None,force_new=False):
        member=self.s.member(uid)
        if not member: return
        text,keys,view=self.render(uid,view or member["view"])
        mid=member["panel"]
        if mid and not force_new:
            try:
                self.api.call("editMessageText",chat_id=uid,message_id=mid,text=text,parse_mode="HTML",reply_markup={"inline_keyboard":keys})
                self.s.panel(uid,mid,view); return
            except APIError as e:
                if "message is not modified" in str(e):
                    self.s.panel(uid,mid,view); return
                if "message to edit not found" not in str(e) and "message can't be edited" not in str(e):
                    raise
        result=self.send(uid,text,keys); self.s.panel(uid,result["message_id"],view)
        if mid:
            try:
                self.api.call("deleteMessage",chat_id=uid,message_id=mid)
            except APIError:
                try:
                    self.api.call("editMessageText",chat_id=uid,message_id=mid,text="Список обновлён ниже.",reply_markup={"inline_keyboard":[]})
                except APIError: pass
    def refresh(self,actor,view=None,new=False):
        self.show(actor,view,new)
        for m in self.s.members():
            if m["id"]!=actor and m["panel"] and m["id"] not in self.modes:
                try:
                    self.show(m["id"])
                except APIError: LOG.warning("Could not refresh another member's panel")
    def message(self,msg):
        if msg.get("chat",{}).get("type")!="private": return
        uid=msg["from"]["id"]
        raw=msg.get("text","").strip()
        if not raw: return
        member=self.s.member(uid)
        if not member:
            cmd=raw.split(maxsplit=1)
            if len(cmd)==2 and cmd[0] in ("/start","/join") and hmac.compare_digest(cmd[1].encode(), self.code.encode()):
                if not self.s.join(uid,msg["from"].get("first_name","Семья")):
                    self.send(uid,"Доступ закрыт. В семейном списке уже два участника.")
                    return
                self.show(uid,"list:0",True)
                if self.username and len(self.s.members())==1:
                    self.send(uid,"Вторая половинка может подключиться по вашей приватной ссылке:\n"+clean(f"https://t.me/{self.username}?start={self.code}"))
                return
            self.send(uid,"🔒 Это приватный семейный бот. Открой ссылку-приглашение или отправь /join и семейный код.")
            return
        if raw.startswith("/"):
            cmd=raw.split(maxsplit=1)[0].split("@")[0]
            self.modes.pop(uid,None)
            if cmd in ("/start","/list","/menu","/cancel","/help"):
                if cmd=="/help": self.send(uid,"Напиши список продуктов сообщением или выбери их в каталоге. ✅ убирает продукт из активного списка; ↩️ возвращает из истории. /list — открыть список.")
                self.show(uid,"list:0",True); return
            if cmd=="/catalog": self.show(uid,"cat",True); return
            if cmd=="/edit": self.show(uid,"manage:0",True); return
            if cmd=="/history": self.show(uid,"hist:0",True); return
            if cmd=="/invite":
                if self.username: self.send(uid, "Личная ссылка для второго участника:\n"+clean(f"https://t.me/{self.username}?start={self.code}"))
                return
            self.send(uid,"Команды: /list /catalog /history /invite /help"); return
        mode=self.modes.pop(uid,None)
        if mode and mode[0]=="qty":
            qty="" if raw in ("-","0") else raw[:36]
            self.s.edit(mode[1],quantity=qty)
            self.refresh(uid,f"edit:{mode[1]}",True); return
        if mode and mode[0]=="search":
            query=raw[:90]
            matches=[(i,name) for i,(_,name) in enumerate(PRODUCTS) if norm(query) in norm(name)]
            self.searches[uid]=(query,matches)
            self.show(uid,"searchresult",True); return
        for name,qty in parse_items(raw):
            self.s.add(name,qty,uid)
        self.refresh(uid,"list:0",True)
    def callback(self,cb):
        uid=cb["from"]["id"]; qid=cb["id"]; data=cb.get("data","")
        msg=cb.get("message",{})
        if msg.get("chat",{}).get("type")!="private" or msg.get("chat",{}).get("id")!=uid or not self.s.member(uid):
            self.answer(qid,"Нет доступа"); return
        self.answer(qid)
        self.modes.pop(uid,None)
        parts=data.split(":"); act=parts[0]
        try:
            if act=="noop": return
            if act in ("list","cat","c","hist","fav","manage","edit","setcat","delask"):
                self.show(uid,data); return
            if act in ("write","search","qty"):
                self.modes[uid]=(act,int(parts[1]) if act=="qty" else None)
                prompt={"write":"✍️ Напиши продукты, каждый с новой строки. Например:\nЯйца 10 шт\nХлеб\nМайонез 2 пачки","search":"🔎 Напиши название или часть названия продукта.","qty":"🔢 Напиши количество (например, 2 пачки). Отправь «-», чтобы убрать количество."}[act]
                self.send(uid,prompt,[[button("Отмена","list:0")]]); return
            if act=="add":
                idx=int(parts[1]); cat,name=PRODUCTS[idx]
                self.s.add(name,"",uid,cat); self.refresh(uid); return
            if act=="favadd":
                x=self.s.one(int(parts[1]))
                if x: self.s.add(x["name"],"",uid,x["category"])
                self.refresh(uid); return
            if act=="searchadd":
                if uid in self.searches:
                    for name,qty in parse_items(self.searches[uid][0]): self.s.add(name,qty,uid)
                self.refresh(uid,"list:0"); return
            if act=="buy":
                member=self.s.member(uid)
                view=member["view"] if member["view"].startswith("list:") else "list:0"
                self.s.buy(int(parts[1]),uid); self.refresh(uid,view); return
            if act=="restore":
                if not self.s.restore(int(parts[1])):
                    self.send(uid,"Товар уже в активном списке или был удалён.")
                view=self.s.member(uid)["view"]
                self.refresh(uid,view if view.startswith("hist:") else "hist:0"); return
            if act=="delete":
                self.s.delete(int(parts[1])); self.refresh(uid,"list:0"); return
            if act=="move" and parts[2] in CAT:
                self.s.edit(int(parts[1]),category=parts[2]); self.refresh(uid,f"edit:{parts[1]}"); return
        except (IndexError,ValueError):
            self.show(uid,"list:0")
    def handle(self,update):
        if "callback_query" in update: self.callback(update["callback_query"])
        elif "message" in update: self.message(update["message"])
    def run(self):
        me=self.api.call("getMe")
        self.username=me["username"]
        self.api.call("setMyCommands",commands=[
            {"command":"list","description":"Общий список покупок"},
            {"command":"catalog","description":"Каталог продуктов"},
            {"command":"history","description":"Купленные товары"},
            {"command":"edit","description":"Изменить или удалить товар"},
            {"command":"invite","description":"Семейная ссылка"},
            {"command":"help","description":"Помощь"}
        ])
        for member in self.s.members():
            if member["panel"]:
                try: self.show(member["id"],"list:0")
                except APIError: LOG.warning("Could not update existing list panel")
        LOG.info("Bot ready: @%s",self.username)
        offset=self.s.offset()
        while True:
            try:
                updates=self.api.call("getUpdates",offset=offset,timeout=30,allowed_updates=["message","callback_query"])
                for u in updates:
                    try:self.handle(u)
                    except (APIError,ValueError,KeyError,IndexError):
                        LOG.warning("An update could not be completed; use /list to reopen.")
                    offset=u["update_id"]+1
                    self.s.set_offset(offset)
            except APIError:
                LOG.warning("Polling interrupted. Retrying in 5 seconds.")
                time.sleep(5)

def main():
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    token=os.environ.get("BOT_TOKEN","").strip()
    code=os.environ.get("FAMILY_CODE","").strip()
    if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+",token):
        raise SystemExit("Set BOT_TOKEN in environment, not in source.")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{16,64}",code):
        raise SystemExit("Set FAMILY_CODE to a private 16–64 character code containing A–Z, a–z, 0–9, _ or -.")
    path=os.environ.get("DB_PATH") or str(Path(os.environ.get("RAILWAY_VOLUME_MOUNT_PATH","data")) / "shopping.sqlite3")
    try: Bot(Storage(path),API(token),code).run()
    except APIError:
        raise SystemExit("Telegram API startup failed. Check BOT_TOKEN and connectivity.") from None

if __name__=="__main__": main()
