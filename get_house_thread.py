from tools import get_chrome
from bs4 import BeautifulSoup
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
import pandas as pd
import sqlite3, time
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
import random


def get_house_page(url, timeout=20):
    chrome = None
    datas = []
    try:
        #delay = random.randint(1, 2)
        print(f"{url}")
        #time.sleep(delay)
        chrome = get_chrome(url, headless=True)
        WebDriverWait(chrome, timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "div.ware-item"))
        )
        soup = BeautifulSoup(chrome.page_source, "lxml")
        houses = soup.find_all("div", class_="ware-item")
        count = 0
        # print(len(houses))

        for house in houses:
            try:
                link = (
                    house.find("div", class_="ware-item__header").find("a").get("href")
                )
                title = house.find("div", class_="ware-item__header").text.strip()
                section = (
                    house.find("span", class_="ware-item__section")
                    .text.strip()
                    .replace("-", "")
                )
                address = house.find("span", class_="ware-item__address").text.strip()
                price = house.find("div", class_="ware-item__price").text.strip()
                data = [
                    span.text.strip()
                    for span in house.find("div", class_="ware-item__attrs").find_all(
                        "span"
                    )
                ]

                if len(data) == 5:
                    data.insert(3, None)

                image_url = house.find("img").get("data-src")
                # print(title, section, address, price, data, link, image_url, sep="\n")
                datas.append([section, title, address, price, link, image_url] + data)
                # print("------------------------------------------------------------")
                count += 1
            except Exception as e:
                pass
                # print(f"錯誤:{e}")

        print(f"總筆數:{len(houses)} 正確筆數:{count}")
        return datas
    except Exception as e:
        print(e)
        return None
    finally:
        if chrome:
            chrome.quit()


def get_max_page(url):
    chrome = None
    try:
        chrome = get_chrome(url)
        print("抓取最大頁數中....")
        WebDriverWait(chrome, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "div.ware-item"))
        )
        soup = BeautifulSoup(chrome.page_source, "lxml")
        pages = int(soup.find("ul", class_="paging").find_all("li")[-1].text.strip())
        return pages
    except Exception as e:
        print(e)
        return None
    finally:
        if chrome:
            chrome.quit()


def write_to_db(data):
    df = pd.DataFrame(
        data,
        columns=[
            "區域",
            "標題",
            "地址",
            "金額",
            "連結",
            "圖片",
            "房型",
            "格局",
            "權狀",
            "主建",
            "屋齡",
            "樓層",
        ],
    )

    ### 儲存資料庫
    with sqlite3.connect("houses.db") as conn:
        df.to_sql("taoyuan", conn, if_exists="append", index=None)

    conn.close()


url = "https://sale.591.com.tw/?regionid=6&firstRow=0&shType=list&type=2"

pages = get_max_page(url)
print(f"最大頁數:{pages}")

start = datetime.now()
print(f"開始時間:{start}")
print("-------------------------------------------------")

### 組合多執行緒的參數
urls = [
    f"https://sale.591.com.tw/?regionid=6&firstRow={i*30}&shType=list&type=2"
    for i in range(pages)
]

with ThreadPoolExecutor(max_workers=5) as executor:
    futures = [executor.submit(get_house_page, url) for url in urls]
    for f in futures:
        # result() 會原地等待並取出函式 return 的值
        data = f.result()
        if not data:
            print("抓取失敗...")
        else:
            write_to_db(data)

print("-------------------------------------------------")
end = datetime.now()
print(f"結束時間:{end} 運行時間:{end-start}")
