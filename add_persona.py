import json

p = {
    "id": "xlink_bt",
    "platform": "android",
    "profile": "Bluetooth accessory owner, 28, uses earbuds daily, expects smooth pairing and clear connection status.",
    "goal": "Explore the XLink app, open its main screen, try the Bluetooth pairing flow, then go through every page and setting you can reach; report anything confusing, broken or missing feedback.",
    "locale": "en-US",
    "geo": [40.7128, -74.006],
    "device": {
        "name": "Pixel 8, Android 17 (API 37.0)",
        "profile": "pixel_8",
        "android_api": "37.0",
        "font_scale": 1.0,
        "theme": "dark",
    },
}
data = json.load(open("personas.json", encoding="utf-8"))
data = [x for x in data if x.get("id") != p["id"]] + [p]
json.dump(data, open("personas.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("persona saved:", p["id"])
