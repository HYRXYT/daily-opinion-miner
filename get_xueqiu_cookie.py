# -*- coding: utf-8 -*-
"""获取雪球 Cookie - 自动检测登录模式"""
import sys
import time

def main():
    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()
    browser = pw.chromium.launch(
        headless=False,
        args=["--disable-blink-features=AutomationControlled"],
    )
    context = browser.new_context(viewport={"width": 1280, "height": 900}, locale="zh-CN")
    context.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined});window.chrome={runtime:{}};")

    page = context.new_page()
    page.goto("https://xueqiu.com/", timeout=30000)

    print("Browser opened. Please log in to Xueqiu.", flush=True)
    print("Waiting for login... (max 3 minutes)", flush=True)

    # 等待用户登录（检测 cookie 变化）
    cookie_str = ""
    for i in range(90):  # 最多等 3 分钟
        time.sleep(2)
        cookies = context.cookies()
        xq_cookies = [c for c in cookies if c.get("domain", "").endswith("xueqiu.com")]
        # 登录后通常会有 xq_a_token 或 u 这样的 cookie
        has_login_cookie = any(c["name"] in ("xq_a_token", "u", "xq_r_token") for c in xq_cookies)
        if has_login_cookie:
            cookie_str = "; ".join(f"{c['name']}={c['value']}" for c in xq_cookies)
            print(f"Login detected! Got {len(xq_cookies)} cookies.", flush=True)
            break
        if i % 15 == 0 and i > 0:
            print(f"Still waiting... ({i*2}s)", flush=True)

    browser.close()
    pw.stop()

    if not cookie_str:
        print("ERROR: No login cookie detected.", flush=True)
        sys.exit(1)

    # 保存到 .env
    env_path = __file__.replace("get_xueqiu_cookie.py", ".env")
    with open(env_path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    found = False
    for i, line in enumerate(lines):
        if "XUEQIU_COOKIE=" in line:
            lines[i] = f"XUEQIU_COOKIE={cookie_str}\n"
            found = True
            break
    if not found:
        lines.append(f"\nXUEQIU_COOKIE={cookie_str}\n")

    with open(env_path, "w", encoding="utf-8") as f:
        f.writelines(lines)

    print(f"Cookie saved to {env_path}", flush=True)
    print("DONE", flush=True)

if __name__ == "__main__":
    main()
