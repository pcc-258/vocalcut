-- mpv helper for the dual-audio "vocals_bypass.mkv".
-- Press A (or the built-in # key) to switch between AI vocals and the original audio.
local function notify()
    mp.osd_message("A：切换 AI 人声 / 原始音轨    Q：退出", 5)
end

mp.add_key_binding("a", "toggle-vocals-original", function()
    mp.command("cycle audio")
end)

mp.register_event("file-loaded", notify)
