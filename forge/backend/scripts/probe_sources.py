"""Free: shows which Wikipedia pages a topic finds, and how much text they have. No AI."""
import asyncio, time, sys, httpx
API = "https://en.wikipedia.org/w/api.php"
TOPICS = ["Friends TV show", "Kakegurui", "Mahabharat", "naruto", "Cricket World Cup", "ipl", "machine learning",
          "harry poter", "Virat Kohli", "World War 2", "chemistry class 10", "Minecraft", "BTS", "महाभारत", "bollywood songs 90s", "One piece anime"]
async def get(c, **p):
    r = await c.get(API, params={"action": "query", "format": "json", "formatversion": 2, **p}); r.raise_for_status(); return r.json()["query"]
async def main():
    async with httpx.AsyncClient(headers={"User-Agent": "trivia-source-check/1.0"}, timeout=8) as c:
        for t in TOPICS:
            t0 = time.monotonic()
            a, b = await asyncio.gather(get(c, list="search", srsearch=t, srlimit=6, srinfo="suggestion"),
                                        get(c, list="search", srsearch=t + " characters", srlimit=4))
            t1 = time.monotonic()
            print(f"\n## {t}  ({t1-t0:.2f}s) {a.get('searchinfo')}")
            print("  plain:", [(s["title"], s["wordcount"]) for s in a["search"]])
            print("  +characters:", [s["title"] for s in b["search"]])
            if a["search"]:
                pages = await asyncio.gather(*(get(c, prop="extracts", explaintext=1, titles=s["title"]) for s in a["search"][:3]))
                print(f"  extracts {time.monotonic()-t1:.2f}s", [len(p["pages"][0].get("extract", "")) for p in pages])
                if t in ("Friends TV show", "Kakegurui", "Mahabharat"):
                    import re
                    for p in pages: print("   ", p["pages"][0]["title"], re.findall(r"^==+ .* ==+$", p["pages"][0].get("extract",""), re.M)[:45])
asyncio.run(main())
