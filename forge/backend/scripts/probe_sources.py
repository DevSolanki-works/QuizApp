"""Free: shows the text a topic finds on Wikipedia. No AI."""
import asyncio, sys, time, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import sources
TOPICS = ["Friends TV show", "Mahabharat", "naruto", "Cricket World Cup", "ipl", "machine learning",
          "harry poter", "Virat Kohli", "World War 2", "chemistry class 10", "Minecraft", "BTS", "महाभारत", "bollywood songs 90s", "One piece anime"]
async def main():
    for t in TOPICS:
        t0 = time.monotonic(); text = await sources.find(t)
        print(f"\n## {t} ({time.monotonic()-t0:.2f}s) {len(text)} letters", re.findall(r"^# .*", text, re.M))
        if t in ("Friends TV show", "Mahabharat", "ipl"): print(re.sub(r"^(.{160}).*", r"\1", text, flags=re.M))
        await asyncio.sleep(3)
asyncio.run(main())
