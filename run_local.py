"""Start the bot on your computer without putting a token into files."""
import getpass
import os
import secrets
from bot import main
if __name__=="__main__":
    os.environ.setdefault("DB_PATH","data/shopping.sqlite3")
    if not os.environ.get("BOT_TOKEN"):
        os.environ["BOT_TOKEN"]=getpass.getpass("Telegram bot token (hidden): ").strip()
    if not os.environ.get("FAMILY_CODE"):
        code=getpass.getpass("Private family code (16+ characters; leave blank to generate): ").strip()
        if not code:
            code=secrets.token_urlsafe(24)
            print("Private family code (save this somewhere safe):",code)
        os.environ["FAMILY_CODE"]=code
    main()
