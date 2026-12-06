# encoding=utf8
import io
import re
import sys
import os
import json
import time
import hmac
import hashlib
import base64
import urllib.parse
import urllib.request
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer,encoding='utf-8')

import undetected_chromedriver as uc
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.common.by import By


RUN_INFO = {
    'points_before': None,
    'points_after': None,
    'checkin': '',
    'tasks_ok': 0,
    'tasks_total': 0,
}


def read_points(driver):
    """读取任务页当前点币积分，返回整数；读取失败返回 None。"""
    try:
        driver.get("https://zodgame.xyz/plugin.php?id=jnbux")
        WebDriverWait(driver, 240).until(lambda x: x.title != "Just a moment...")
        el = driver.find_element(By.XPATH, '//li[contains(text(), "点币: ")]')
        text = el.get_attribute("textContent") or ""
        m = re.search(r'点币:\s*(\d+)', text)
        return int(m.group(1)) if m else None
    except Exception:
        return None


def points_change_section():
    """积分有变化时生成钉钉 markdown 段落，无变化返回空串。"""
    before = RUN_INFO.get('points_before')
    after = RUN_INFO.get('points_after')
    if before is None or after is None or before == after:
        return ''
    delta = after - before
    sign = '+' if delta > 0 else '-'
    triggers = []
    if RUN_INFO.get('checkin'):
        triggers.append('每日签到')
    if RUN_INFO.get('tasks_total'):
        triggers.append(f"广告任务 {RUN_INFO['tasks_ok']}/{RUN_INFO['tasks_total']}")
    trigger_text = '、'.join(triggers) if triggers else '未知'
    return (
        f"\n\n### 积分变化\n\n"
        f"- 变化前：{before}\n"
        f"- 变化后：{after}\n"
        f"- 变化值：{sign}{abs(delta)}\n"
        f"- 触发任务：{trigger_text}"
    )


def send_dingtalk_notification(webhook, secret, message):
    """发送钉钉机器人通知（支持加签）"""
    timestamp = str(round(time.time() * 1000))

    if secret:
        string_to_sign = f"{timestamp}\n{secret}"
        hmac_code = hmac.new(
            secret.encode("utf-8"),
            string_to_sign.encode("utf-8"),
            digestmod=hashlib.sha256,
        ).digest()
        sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
        url = f"{webhook}&timestamp={timestamp}&sign={sign}"
    else:
        url = webhook

    headers = {"Content-Type": "application/json"}
    payload = {
        "msgtype": "markdown",
        "markdown": {
            "title": "ZodGame 签到通知",
            "text": message,
        },
    }
    data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers)
    resp = urllib.request.urlopen(req)
    result = json.loads(resp.read().decode("utf-8"))
    if result.get("errcode") == 0:
        print("【通知】钉钉通知发送成功。")
    else:
        print(f"【通知】钉钉通知发送失败: {result}")

def zodgame_checkin(driver, formhash):
    checkin_url = "https://zodgame.xyz/plugin.php?id=dsu_paulsign:sign&operation=qiandao&infloat=1&inajax=0"    
    checkin_query = """
        (function (){
        var request = new XMLHttpRequest();
        var fd = new FormData();
        fd.append("formhash","%s");
        fd.append("qdxq","kx");
        request.open("POST","%s",false);
        request.withCredentials=true;
        request.send(fd);
        return request;
        })();
        """ % (formhash, checkin_url)
    checkin_query = checkin_query.replace("\n", "")
    driver.set_script_timeout(240)
    resp = driver.execute_script("return " + checkin_query)
    match = re.search('<div class="c">\r\n(.*?)</div>\r\n', resp["response"], re.S)
    message = match[1] if match is not None else "签到失败"
    print(f"【签到】{message}")
    RUN_INFO['checkin'] = message
    return "恭喜你签到成功!" in message or "您今日已经签到，请明天再来" in message


def zodgame_task(driver, formhash):

    def clear_handles(driver, main_handle):
        handles = driver.window_handles[:]
        for handle in handles:
            if handle != main_handle:
                driver.switch_to.window(handle)
                driver.close()
        driver.switch_to.window(main_handle)
      
    def show_task_reward(driver):
        driver.get("https://zodgame.xyz/plugin.php?id=jnbux")
        try:
            WebDriverWait(driver, 240).until(
                lambda x: x.title != "Just a moment..."
            )
            text = driver.find_element(By.XPATH, '//li[contains(text(), "点币: ")]').get_attribute("textContent")
            print(f"【Log】{text[:-2]}")
            m = re.search(r'点币:\s*(\d+)', text)
            if m:
                RUN_INFO['points_after'] = int(m.group(1))
        except:
            pass

    driver.get("https://zodgame.xyz/plugin.php?id=jnbux")
    WebDriverWait(driver, 240).until(
        lambda x: x.title != "Just a moment..."
    )

    join_bux = driver.find_elements(By.XPATH, '//font[text()="开始参与任务"]')
    if len(join_bux) != 0 :    
        driver.get(f"https://zodgame.xyz/plugin.php?id=jnbux:jnbux&do=join&formhash={formhash}")
        WebDriverWait(driver, 240).until(
            lambda x: x.title != "Just a moment..."
        )
        driver.get("https://zodgame.xyz/plugin.php?id=jnbux")
        WebDriverWait(driver, 240).until(
            lambda x: x.title != "Just a moment..."
        )

    join_task_a = driver.find_elements(By.XPATH, '//a[text()="参与任务"]')
    success = True

    if len(join_task_a) == 0:
        print("【任务】所有任务均已完成。")
        return success
    handle = driver.current_window_handle
    for idx, a in enumerate(join_task_a):
        on_click = a.get_attribute("onclick")
        try:
            function = re.search("""openNewWindow(.*?)\(\)""", on_click, re.S)[0]
            script = driver.find_element(By.XPATH, f'//script[contains(text(), "{function}")]').get_attribute("text")
            task_url = re.search("""window.open\("(.*)", "newwindow"\)""", script, re.S)[1]
            driver.execute_script(f"""window.open("https://zodgame.xyz/{task_url}")""")
            driver.switch_to.window(driver.window_handles[-1])
            try:
                WebDriverWait(driver, 240).until(
                    lambda x: x.find_elements(By.XPATH, '//div[text()="成功！"]')
                )
            except:
                print(f"【Log】任务 {idx+1} 广告页检查失败。")
                pass

            try:     
                check_url = re.search("""showWindow\('check', '(.*)'\);""", on_click, re.S)[1]
                driver.get(f"https://zodgame.xyz/{check_url}")
                WebDriverWait(driver, 240).until(
                    lambda x: len(x.find_elements(By.XPATH, '//p[contains(text(), "检查成功, 积分已经加入您的帐户中")]')) != 0 
                        or x.title == "BUX广告点击赚积分 - ZodGame论坛 - Powered by Discuz!"
                )
            except:
                print(f"【Log】任务 {idx+1} 确认页检查失败。")
                pass

            print(f"【任务】任务 {idx+1} 成功。")
        except Exception as e:
            success = False
            print(f"【任务】任务 {idx+1} 失败。", type(e))
        finally:
            clear_handles(driver, handle)
    
    show_task_reward(driver)

    return success

def zodgame(cookie_string):
    options = uc.ChromeOptions()
    options.add_argument("--disable-popup-blocking")
    driver = uc.Chrome(driver_executable_path = """C:\SeleniumWebDrivers\ChromeDriver\chromedriver.exe""",
                       browser_executable_path = """C:\Program Files\Google\Chrome\Application\chrome.exe""",
                       options = options)

    if cookie_string.startswith("cookie:"):
        cookie_string = cookie_string[len("cookie:"):]
    cookie_string = cookie_string.replace("/","%2")
    cookie_dict = [
        {"name" : x.split('=')[0].strip(), "value": x.split('=')[1].strip()}
        for x in cookie_string.split(';')
    ]

    def inject_cookies():
        driver.delete_all_cookies()
        for cookie in cookie_dict:
            if cookie["name"] in ["qhMq_2132_saltkey", "qhMq_2132_auth"]:
                driver.add_cookie({
                    "domain": "zodgame.xyz",
                    "name": cookie["name"],
                    "value": cookie["value"],
                    "path": "/",
                })

    driver.get("https://zodgame.xyz/")
    inject_cookies()
    driver.get("https://zodgame.xyz/")

    max_retries = 5
    for attempt in range(max_retries):
        WebDriverWait(driver, 240).until(
            lambda x: x.title != "Just a moment..."
        )
        if len(driver.find_elements(By.XPATH, '//a[text()="用户名"]')) == 0:
            break
        page_title = driver.title
        print(f"【登录】登录检查失败，可能被 CloudFlare 拦截，重试中 ({attempt + 1}/{max_retries})...")
        print(f"【登录】当前页面标题: {page_title}")
        if attempt < max_retries - 1:
            time.sleep(30)
            driver.get("https://zodgame.xyz/")
            inject_cookies()
            driver.get("https://zodgame.xyz/")
    else:
        driver.close()
        driver.quit()
        raise AssertionError("Login fails. Please check your cookie.")
        
    formhash = driver.find_element(By.XPATH, '//input[@name="formhash"]').get_attribute('value')

    # 签到前先记录积分，用于变化推送（读取失败则 RUN_INFO 保持 None，通知里自动忽略）
    RUN_INFO['points_before'] = read_points(driver)

    assert zodgame_checkin(driver, formhash) and zodgame_task(driver, formhash), "Checkin failed or task failed."

    driver.close()
    driver.quit()
    
if __name__ == "__main__":
    cookie_string = sys.argv[1]
    assert cookie_string

    dingtalk_webhook = os.environ.get("DINGTALK_WEBHOOK")
    dingtalk_secret = os.environ.get("DINGTALK_SECRET")

    try:
        zodgame(cookie_string)
    except Exception as e:
        if dingtalk_webhook:
            message = (
                f"### ZodGame 签到任务执行失败\n\n"
                f"- 时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                f"- 状态: 失败\n"
                f"- 错误: {e}"
            )
            try:
                send_dingtalk_notification(dingtalk_webhook, dingtalk_secret, message)
            except Exception as notify_err:
                print(f"【通知】钉钉通知发送异常: {notify_err}")
        raise

    if dingtalk_webhook:
        message = (
            f"### ZodGame 签到任务执行成功\n\n"
            f"- 时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"- 状态: 成功"
        )
        # 积分有增减时附加变化明细；无变化或读取失败时不附加
        message += points_change_section()
        try:
            send_dingtalk_notification(dingtalk_webhook, dingtalk_secret, message)
        except Exception as e:
            print(f"【通知】钉钉通知发送异常: {e}")
    else:
        print("【通知】未配置 DINGTALK_WEBHOOK，跳过通知。")
