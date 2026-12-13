import os
import re
import json
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import requests
from bs4 import BeautifulSoup
from flask import Flask, request, jsonify, send_from_directory

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "data" / "products.xlsx"
CACHE_FILE = BASE_DIR / "data" / "website_cache.json"

app = Flask(__name__, static_folder=None)

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
VINAMILK_DOMAIN = "www.vinamilk.com.vn"

REQUIRED_COLUMNS = [
    "Tên sản phẩm", "Nhóm sản phẩm", "Đối tượng sử dụng ",
    "Thành phần", "Thông tin dinh dưỡng", "Hướng dẫn sử dụng",
    "Giá bán", "Nguồn thông tin"
]

def clean(value):
    if pd.isna(value):
        return ""
    return str(value).strip()

def normalize(text):
    text = unicodedata.normalize("NFD", str(text).lower())
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = text.replace("đ", "d")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()

def load_products():
    if not DATA_FILE.exists():
        raise FileNotFoundError("Không tìm thấy data/products.xlsx")
    frame = pd.read_excel(DATA_FILE).fillna("")
    # Chuẩn hóa tên cột có khoảng trắng thừa ở đầu/cuối.
    frame.columns = [str(c).strip() for c in frame.columns]
    rows = []
    for _, item in frame.iterrows():
        row = {str(k).strip(): clean(v) for k, v in item.to_dict().items()}
        if row.get("Tên sản phẩm"):
            rows.append(row)
    return rows

PRODUCTS = load_products()

def valid_official_url(url):
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and parsed.hostname in (
            "vinamilk.com.vn", "www.vinamilk.com.vn"
        )
    except Exception:
        return False

def load_cache():
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}

def save_cache(cache):
    try:
        CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass

WEBSITE_CACHE = load_cache()

def fetch_official_page(url):
    """Chỉ lấy trang công khai thuộc tên miền Vinamilk, giới hạn nội dung và thời gian."""
    if not valid_official_url(url):
        return ""
    cached = WEBSITE_CACHE.get(url)
    if cached and time.time() - cached.get("saved_at", 0) < 24 * 60 * 60:
        return cached.get("text", "")
    try:
        response = requests.get(
            url,
            timeout=7,
            headers={"User-Agent": "Mozilla/5.0 (compatible; VinamilkProductAssistant/1.0)"}
        )
        response.raise_for_status()
        if "text/html" not in response.headers.get("Content-Type", ""):
            return ""
        soup = BeautifulSoup(response.text, "html.parser")
        for tag in soup(["script", "style", "noscript", "svg", "header", "footer", "nav"]):
            tag.decompose()
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        content = " ".join(soup.stripped_strings)
        text = (title + "\n" + content)[:9000]
        WEBSITE_CACHE[url] = {"saved_at": time.time(), "text": text}
        save_cache(WEBSITE_CACHE)
        return text
    except Exception:
        return ""

def score_product(query, product):
    q = normalize(query)
    name = normalize(product.get("Tên sản phẩm", ""))
    group = normalize(product.get("Nhóm sản phẩm", ""))
    target = normalize(product.get("Đối tượng sử dụng", ""))
    combined = normalize(" ".join(str(v) for v in product.values()))
    score = 0
    if name and name in q:
        score += 18
    for token in set(q.split()):
        if len(token) < 2:
            continue
        if token in name.split():
            score += 5
        elif token in target.split():
            score += 3
        elif token in group.split():
            score += 2
        elif token in combined:
            score += 0.6
    # Tăng khả năng tìm kiếm theo nhóm tuổi phổ biến.
    age_patterns = [
        (r"\b0\s*[-đến ]\s*6\s*tháng", ["0 6 thang", "0-6 thang"]),
        (r"\b6\s*[-đến ]\s*12\s*tháng", ["6 12 thang", "6-12 thang"]),
        (r"\b2\s*tuổi", ["2 tuoi"]),
    ]
    return score

def retrieve_products(query, limit=4):
    ranked = sorted(
        [(score_product(query, p), p) for p in PRODUCTS],
        key=lambda x: x[0],
        reverse=True
    )
    # Nếu có điểm phù hợp, lấy tối đa 4 sản phẩm; luôn tránh trả kết quả ngẫu nhiên.
    return [p for score, p in ranked[:limit] if score >= 1.2]

def make_context(products):
    sections = []
    for i, p in enumerate(products, 1):
        url = p.get("Nguồn thông tin", "")
        website_text = fetch_official_page(url) if valid_official_url(url) else ""
        fields = [
            f"SẢN PHẨM {i}: {p.get('Tên sản phẩm','')}",
            f"Nhóm sản phẩm: {p.get('Nhóm sản phẩm','')}",
            f"Đối tượng sử dụng: {p.get('Đối tượng sử dụng','')}",
            f"Thành phần: {p.get('Thành phần','')}",
            f"Thông tin dinh dưỡng: {p.get('Thông tin dinh dưỡng','')}",
            f"Hướng dẫn sử dụng: {p.get('Hướng dẫn sử dụng','')}",
            f"Giá bán trong file dữ liệu: {p.get('Giá bán','')}",
            f"Link chính thức: {url}",
        ]
        if website_text:
            fields.append("NỘI DUNG TRÍCH XUẤT TỪ TRANG VINAMILK CÔNG KHAI:\n" + website_text[:4500])
        sections.append("\n".join(fields))
    return "\n\n---\n\n".join(sections)

def ask_openai(question, context):
    from openai import OpenAI
    client = OpenAI(api_key=OPENAI_API_KEY)
    system_prompt = """
Bạn là trợ lý tư vấn khách hàng cho thương hiệu Vinamilk, trả lời bằng tiếng Việt tự nhiên,
thân thiện, ngắn gọn, dễ đọc. Chỉ sử dụng dữ liệu được cung cấp trong CONTEXT.
Không tự bịa thành phần, hàm lượng, giá, công dụng, đối tượng sử dụng hoặc hướng dẫn.
Nếu dữ liệu không có hoặc hai nguồn khác nhau, nói rõ chưa đủ dữ liệu/xuất hiện khác biệt,
không tự đoán. Giá trong file là giá tham khảo tại thời điểm dữ liệu được thu thập, có thể
thay đổi; nhắc khách kiểm tra trang chính thức/nhà bán lẻ. Với sản phẩm cho trẻ nhỏ, không
đưa ra chẩn đoán hay lời khuyên y tế; chỉ nhắc đúng độ tuổi ghi trong dữ liệu và khuyến nghị
hỏi chuyên gia y tế khi có nhu cầu đặc biệt. Không khẳng định sản phẩm điều trị hoặc phòng bệnh.
Trình bày có tiêu đề ngắn và gạch đầu dòng khi phù hợp. Cuối câu trả lời ghi rõ nguồn sản phẩm
và đường dẫn chính thức nếu có trong context. Nếu không tìm thấy sản phẩm phù hợp, hỏi khách
tên sản phẩm/độ tuổi/nhu cầu cụ thể hơn.
"""
    result = client.chat.completions.create(
        model=OPENAI_MODEL,
        temperature=0.2,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": "CONTEXT DỮ LIỆU:\n" + (context or "Không tìm thấy dữ liệu phù hợp.") +
             "\n\nCÂU HỎI KHÁCH HÀNG:\n" + question}
        ]
    )
    return result.choices[0].message.content.strip()

def basic_answer(question, products):
    if not products:
        return ("Mình chưa tìm thấy sản phẩm phù hợp trong dữ liệu hiện có. "
                "Bạn thử nhập tên sản phẩm cụ thể hoặc cho mình biết nhóm sản phẩm/độ tuổi nhé.")
    lines = ["Mình tìm thấy thông tin sau trong dữ liệu Vinamilk:"]
    for p in products[:3]:
        lines.append(
            "\n• " + p.get("Tên sản phẩm", "") +
            "\n  - Nhóm: " + p.get("Nhóm sản phẩm", "") +
            "\n  - Đối tượng: " + p.get("Đối tượng sử dụng", "") +
            "\n  - Giá tham khảo: " + p.get("Giá bán", "Chưa có dữ liệu")
        )
        if p.get("Nguồn thông tin"):
            lines.append("  - Trang sản phẩm: " + p["Nguồn thông tin"])
    lines.append("\nĐây là kết quả tra cứu cơ bản. Hãy cấu hình OPENAI_API_KEY trên Render để bật tư vấn AI linh hoạt.")
    return "\n".join(lines)

@app.get("/")
def home():
    return send_from_directory(BASE_DIR, "index.html")

@app.get("/health")
def health():
    return jsonify({"status": "ok", "products_loaded": len(PRODUCTS)})

@app.post("/api/chat")
def chat():
    data = request.get_json(silent=True) or {}
    question = str(data.get("message", "")).strip()
    if not question:
        return jsonify({"error": "Bạn hãy nhập câu hỏi nhé."}), 400
    if len(question) > 1500:
        return jsonify({"error": "Câu hỏi quá dài. Vui lòng rút gọn dưới 1.500 ký tự."}), 400
    matches = retrieve_products(question)
    context = make_context(matches)
    try:
        if OPENAI_API_KEY:
            answer = ask_openai(question, context)
        else:
            answer = basic_answer(question, matches)
    except Exception as exc:
        # Không trả lộ API key hay chi tiết cấu hình nội bộ cho trình duyệt.
        app.logger.exception("AI request failed")
        answer = basic_answer(question, matches)
        answer += "\n\nHiện AI chưa phản hồi được; mình đang hiển thị dữ liệu tra cứu cơ bản."
    sources = []
    for p in matches:
        url = p.get("Nguồn thông tin", "")
        if url and valid_official_url(url) and url not in [x["url"] for x in sources]:
            sources.append({"title": p.get("Tên sản phẩm", "Vinamilk"), "url": url})
    return jsonify({"answer": answer, "sources": sources, "matched_products": len(matches)})

if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False)
