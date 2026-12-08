import json
import os
import re
import threading
import urllib.parse
import urllib.request
from bs4 import BeautifulSoup
import flet as ft


DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "manga_offline_data")
SITES_FILE = os.path.join(DATA_DIR, "sites.json")
CHAPTERS_DIR = os.path.join(DATA_DIR, "chapters")

DEFAULT_SITES = [
    {"name": "موقع مانجا عربي (مثال)", "url": "https://example.com"},
]


def ensure_dirs():
    os.makedirs(CHAPTERS_DIR, exist_ok=True)
    if not os.path.exists(SITES_FILE):
        with open(SITES_FILE, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_SITES, f, ensure_ascii=False, indent=2)


def load_sites() -> list[dict]:
    ensure_dirs()
    try:
        with open(SITES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else DEFAULT_SITES
    except Exception:
        return DEFAULT_SITES


def save_sites(sites: list[dict]):
    ensure_dirs()
    with open(SITES_FILE, "w", encoding="utf-8") as f:
        json.dump(sites, f, ensure_ascii=False, indent=2)


def sanitize_name(name: str) -> str:
    cleaned = re.sub(r'[\\/*?:"<>|]+', "_", name).strip()
    return cleaned[:60] if cleaned else "chapter"


def fetch_html(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Linux; Android 13; Mobile) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Mobile Safari/537.36"
            ),
            "Referer": url,
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read()
        encoding = resp.headers.get_content_charset() or "utf-8"
        return raw.decode(encoding, errors="replace")


def extract_image_urls(page_url: str, html_content: str) -> list[str]:
    soup = BeautifulSoup(html_content, "html.parser")
    urls: list[str] = []
    seen: set[str] = set()

    for img in soup.find_all("img"):
        candidate = (
            img.get("data-src")
            or img.get("data-lazy-src")
            or img.get("data-original")
            or img.get("src")
            or ""
        ).strip()
        if not candidate or candidate.startswith("data:image/svg"):
            continue
        full_url = urllib.parse.urljoin(page_url, candidate)
        lower = full_url.lower()
        # استبعاد الصور الصغيرة الشائعة مثل الشعارات والأيقونات
        if any(skip in lower for skip in ["logo", "icon", "avatar", "banner-ad", "favicon"]):
            continue
        if full_url not in seen:
            seen.add(full_url)
            urls.append(full_url)
    return urls


def download_chapter_to_html(page_url: str, title_hint: str, on_status) -> str:
    on_status("جاري جلب صفحة الفصل...")
    html_text = fetch_html(page_url)
    img_urls = extract_image_urls(page_url, html_text)
    if not img_urls:
        raise ValueError("لم يتم العثور على صور مباشرة في الصفحة (قد يعتمد الموقع على تحميل ديناميكي أو حماية).")

    folder_name = sanitize_name(title_hint or urllib.parse.urlparse(page_url).path.strip("/").replace("/", "_"))
    out_dir = os.path.join(CHAPTERS_DIR, folder_name)
    imgs_dir = os.path.join(out_dir, "images")
    os.makedirs(imgs_dir, exist_ok=True)

    saved_imgs: list[str] = []
    total = len(img_urls)
    for idx, img_url in enumerate(img_urls, start=1):
        on_status(f"تحميل الصور: {idx} / {total}")
        ext = os.path.splitext(urllib.parse.urlparse(img_url).path)[1].lower()
        if ext not in [".jpg", ".jpeg", ".png", ".webp", ".gif"]:
            ext = ".jpg"
        img_filename = f"{idx:03d}{ext}"
        img_path = os.path.join(imgs_dir, img_filename)

        req = urllib.request.Request(
            img_url,
            headers={
                "User-Agent": "Mozilla/5.0 (Linux; Android 13; Mobile)",
                "Referer": page_url,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                with open(img_path, "wb") as f_img:
                    f_img.write(resp.read())
            saved_imgs.append(f"images/{img_filename}")
        except Exception:
            continue

    if not saved_imgs:
        raise RuntimeError("تعذر تحميل صور الفصل من الروابط المستخرجة.")

    img_tags = "\n".join(
        f'<img src="{src}" alt="صفحة {i}" loading="lazy" />'
        for i, src in enumerate(saved_imgs, start=1)
    )

    html_doc = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{sanitize_name(title_hint or "فصل محفوظ")}</title>
<style>
  body {{
    margin: 0;
    padding: 0;
    background: #111;
    color: #eee;
    font-family: sans-serif;
    text-align: center;
  }}
  .topbar {{
    position: sticky;
    top: 0;
    background: rgba(20, 20, 20, 0.92);
    padding: 10px;
    border-bottom: 1px solid #2b2b2b;
    font-size: 14px;
    z-index: 10;
  }}
  .reader {{
    max-width: 900px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 0;
  }}
  .reader img {{
    width: 100%;
    height: auto;
    display: block;
    user-select: none;
  }}
</style>
</head>
<body>
  <div class="topbar">عدد الصفحات المحفوظة: {len(saved_imgs)} — قراءة محلية سريعة</div>
  <div class="reader">
    {img_tags}
  </div>
</body>
</html>
"""
    index_path = os.path.join(out_dir, "chapter.html")
    with open(index_path, "w", encoding="utf-8") as f_html:
        f_html.write(html_doc)
    return index_path


def main(page: ft.Page):
    page.title = "قارئ المانجا المحلي (HTML)"
    page.rtl = True
    page.theme_mode = ft.ThemeMode.DARK
    page.scroll = ft.ScrollMode.AUTO

    sites = load_sites()
    status_text = ft.Text("جاهز", color=ft.Colors.CYAN_200)
    progress_bar = ft.ProgressBar(visible=False)

    site_name_input = ft.TextField(label="اسم الموقع المضاف", dense=True)
    site_url_input = ft.TextField(label="رابط الموقع (https://...)", dense=True)
    sites_dropdown = ft.Dropdown(
        label="اختر موقعاً محفوظاً (اختياري)",
        options=[ft.dropdown.Option(s["url"], text=f'{s["name"]} ({s["url"]})') for s in sites],
    )

    chapter_url_input = ft.TextField(label="رابط صفحة الفصل (المانجا / المانهوا)", expand=True)
    chapter_title_input = ft.TextField(label="اسم الفصل (اختياري)", expand=True)

    saved_list_column = ft.Column(spacing=8)

    def refresh_sites_dropdown():
        sites_dropdown.options = [
            ft.dropdown.Option(s["url"], text=f'{s["name"]} ({s["url"]})') for s in sites
        ]
        page.update()

    def refresh_saved_chapters():
        ensure_dirs()
        saved_list_column.controls.clear()
        entries = sorted(os.listdir(CHAPTERS_DIR), reverse=True)
        for name in entries:
            html_file = os.path.join(CHAPTERS_DIR, name, "chapter.html")
            if os.path.exists(html_file):
                saved_list_column.controls.append(
                    ft.Card(
                        content=ft.ListTile(
                            leading=ft.Icon(ft.Icons.MENU_BOOK),
                            title=ft.Text(name),
                            subtitle=ft.Text(html_file, size=11, max_lines=1),
                            trailing=ft.IconButton(
                                icon=ft.Icons.OPEN_IN_NEW,
                                tooltip="فتح الملف",
                                on_click=lambda e, p=html_file: page.launch_url(f"file://{p}"),
                            ),
                        )
                    )
                )
        page.update()

    def add_site_click(e):
        name = (site_name_input.value or "").strip()
        url = (site_url_input.value or "").strip()
        if not url.startswith(("http://", "https://")):
            status_text.value = "يرجى إدخال رابط موقع صحيح يبدأ بـ http:// أو https://"
            page.update()
            return
        sites.append({"name": name or url, "url": url})
        save_sites(sites)
        site_name_input.value = ""
        site_url_input.value = ""
        refresh_sites_dropdown()
        status_text.value = "تمت إضافة الموقع بنجاح."
        page.update()

    def set_status(msg: str):
        status_text.value = msg
        page.update()

    def save_chapter_worker(url: str, title: str):
        try:
            out_html = download_chapter_to_html(url, title, set_status)
            progress_bar.visible = False
            status_text.value = f"تم حفظ الفصل كـ HTML بنجاح: {out_html}"
            refresh_saved_chapters()
        except Exception as ex:
            progress_bar.visible = False
            status_text.value = f"تعذر الحفظ: {ex}"
            page.update()

    def save_chapter_click(e):
        url = (chapter_url_input.value or "").strip()
        title = (chapter_title_input.value or "").strip()
        if not url.startswith(("http://", "https://")):
            status_text.value = "يرجى إدخال رابط فصل صحيح."
            page.update()
            return
        progress_bar.visible = True
        status_text.value = "بدء المعالجة..."
        page.update()
        threading.Thread(target=save_chapter_worker, args=(url, title), daemon=True).start()

    page.add(
        ft.Text("قارئ وحافظ فصول المانجا (HTML)", size=22, weight=ft.FontWeight.BOLD),
        ft.Divider(),
        ft.Text("1. إدارة المواقع", size=16, weight=ft.FontWeight.BOLD),
        ft.Row([site_name_input, site_url_input]),
        ft.ElevatedButton("إضافة الموقع", icon=ft.Icons.ADD, on_click=add_site_click),
        sites_dropdown,
        ft.Divider(),
        ft.Text("2. حفظ فصل كصفحة HTML للقراءة السريعة", size=16, weight=ft.FontWeight.BOLD),
        chapter_url_input,
        chapter_title_input,
        ft.ElevatedButton(
            "حفظ الفصل كـ HTML",
            icon=ft.Icons.DOWNLOAD,
            on_click=save_chapter_click,
        ),
        progress_bar,
        status_text,
        ft.Divider(),
        ft.Text("3. الفصول المحفوظة", size=16, weight=ft.FontWeight.BOLD),
        saved_list_column,
    )

    refresh_saved_chapters()


if __name__ == "__main__":
    ft.app(target=main)
