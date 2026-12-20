from tools import get_chrome
from bs4 import BeautifulSoup
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


def get_house_page(url, timeout=10):
    chrome = None
    datas = []
    try:
        chrome = get_chrome(url, headless=True)
        print("等待中....")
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


import pandas as pd
import sqlite3, time
from datetime import datetime

url = "https://sale.591.com.tw/?regionid=6&firstRow=0&shType=list&type=2"

pages = get_max_page(url)
print(f"最大頁數:{pages}")

start = datetime.now()
print(f"開始時間:{start}")
print("-------------------------------------------------")
for i in range(pages):
    url = f"https://sale.591.com.tw/?regionid=6&firstRow={i*30}&shType=list&type=2"
    print(f"page:{i+1}=>{url}")
    data = get_house_page(url)
    if not data:
        print("抓取失敗...")
        continue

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
    time.sleep(2)

print("-------------------------------------------------")
end = datetime.now()
print(f"結束時間:{end} 運行時間:{end-start}")
