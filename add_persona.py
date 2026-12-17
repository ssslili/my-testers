import json

p = {
    "id": "xlink_bt_test",
    "platform": "android",
    "profile": "Bluetooth accessory owner, 28, uses earbuds daily, wants a quick check that nearby devices show up and chatting opens.",
    "goal": "Short test of the XLink app (com.comm.xlink). If the app is not already on screen, open it with: adb shell am start -n com.comm.xlink/.ui.MainActivity . Then: 1) take one screenshot of the main Discover screen; 2) if a nearby device is listed, tap it once to open the chat screen and take one screenshot; 3) stop immediately and write results/xlink_bt_test/report.md and findings.json summarizing what you saw (score /10, issues with severity and screenshot numbers). Use at most 3 actions total. Do not make calls, do not open Settings, do not explore further pages.",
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
