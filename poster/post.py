"""Tarsi auto-poster: posts the next due video in queue.json to the Facebook Page and Instagram (Reels)
using Meta's Graph API, then sends the video + TikTok caption to Telegram so it can be posted on TikTok
with a trending sound. Runs on GitHub Actions - no Claude, no Zapier needed.

Secrets (GitHub repo -> Settings -> Secrets and variables -> Actions):
  META_PAGE_TOKEN  long-lived Facebook Page access token (pages_manage_posts, instagram_content_publish ...)
  FB_PAGE_ID       1530449996809896
  IG_USER_ID       17841467324170632
  TG_TOKEN, TG_CHAT_ID   optional: Telegram bot to send the TikTok hand-off
Optional variable: GRAPH_VERSION (default v24.0)
Env MODE=check -> only test that the token works, post nothing.
"""
import datetime as dt, json, os, sys, time
import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
QUEUE = os.path.join(ROOT, "queue.json")
RAW = "https://raw.githubusercontent.com/TarsiReview/Tarsi-media/main/"
G = "https://graph.facebook.com/" + (os.environ.get("GRAPH_VERSION") or "v24.0")
TOKEN = os.environ.get("META_PAGE_TOKEN", "")
PAGE = os.environ.get("FB_PAGE_ID", "")
IG = os.environ.get("IG_USER_ID", "")
TG_TOKEN, TG_CHAT = os.environ.get("TG_TOKEN", ""), os.environ.get("TG_CHAT_ID", "")
MANILA = dt.timezone(dt.timedelta(hours=8))


def tg(text):
    print(text)
    if TG_TOKEN and TG_CHAT:
        requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage", data=dict(chat_id=TG_CHAT, text=text), timeout=20)


def check():
    r = requests.get(f"{G}/{PAGE}", params=dict(fields="name", access_token=TOKEN), timeout=30).json()
    i = requests.get(f"{G}/{IG}", params=dict(fields="username", access_token=TOKEN), timeout=30).json()
    print("Facebook Page:", r); print("Instagram:", i)
    ok = "name" in r and "username" in i
    tg("✅ Tarsi auto-poster: token works for Facebook + Instagram" if ok else f"❌ Tarsi auto-poster token problem: FB {r.get('error', {}).get('message')} | IG {i.get('error', {}).get('message')}")
    return ok


def post_facebook(url, title, caption):
    r = requests.post(f"{G}/{PAGE}/videos", data=dict(file_url=url, title=title, description=caption, access_token=TOKEN), timeout=300).json()
    if "id" not in r: raise RuntimeError(f"Facebook: {r}")
    return r["id"]


def post_instagram(url, caption):
    c = requests.post(f"{G}/{IG}/media", data=dict(media_type="REELS", video_url=url, caption=caption, share_to_feed="true", access_token=TOKEN), timeout=120).json()
    if "id" not in c: raise RuntimeError(f"Instagram container: {c}")
    for _ in range(40):                       # wait up to ~10 min for Instagram to process the video
        time.sleep(15)
        s = requests.get(f"{G}/{c['id']}", params=dict(fields="status_code,status", access_token=TOKEN), timeout=30).json()
        if s.get("status_code") == "FINISHED": break
        if s.get("status_code") == "ERROR": raise RuntimeError(f"Instagram processing: {s}")
    p = requests.post(f"{G}/{IG}/media_publish", data=dict(creation_id=c["id"], access_token=TOKEN), timeout=120).json()
    if "id" not in p: raise RuntimeError(f"Instagram publish: {p}")
    return p["id"]


def main():
    if os.environ.get("MODE") == "check":
        sys.exit(0 if check() else 1)
    q = json.load(open(QUEUE))
    today = dt.datetime.now(MANILA).date().isoformat()
    due = [x for x in q if not x.get("posted") and x["date"] <= today]
    if not due:
        print("Nothing due today."); return
    x = due[0]; url = RAW + x["file"]
    done, errors = [], []
    for name, fn in (("Facebook", lambda: post_facebook(url, x["title"], x["caption"])), ("Instagram", lambda: post_instagram(url, x["caption"]))):
        if x.get("posted_" + name.lower()): continue
        try:
            fn(); x["posted_" + name.lower()] = today; done.append(name)
        except Exception as e:
            errors.append(f"{name}: {e}")
    if x.get("posted_facebook") and x.get("posted_instagram"):
        x["posted"] = today
    json.dump(q, open(QUEUE, "w"), indent=1, ensure_ascii=False)
    msg = f"📣 Tarsi auto-post: {x['title']}\nPosted: {', '.join(done) or 'nothing'}"
    if errors: msg += "\n⚠️ " + "\n⚠️ ".join(errors)[:1500]
    msg += f"\n\n🎵 TikTok (post it yourself with a trending sound):\nVideo: {url}\nCaption:\n{x.get('tiktok', x['caption'])}"
    tg(msg)
    if errors: sys.exit(1)


if __name__ == "__main__":
    main()
