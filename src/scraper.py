import os, json, time, requests
from datetime import datetime, timezone
import gspread
from google.oauth2.service_account import Credentials

SHEET_NAME = "Latin Leap - Dealflow Automatizado"
LATAM_KEYWORDS = ["latam","latin america","latinoamerica","mexico","colombia","argentina","chile","peru","uruguay","ecuador","bolivia","costa rica","panama","startup","emprendimiento","fintech","edtech","healthtech","agritech","saas","pre-seed","preseed","seed"]
TARGET_SECTORS = ["fintech","edtech","healthtech","agritech","saas","ecommerce","logistics","proptech","insurtech","legaltech","hrtech","climatetech","marketplace"]
HEADERS = ["Fecha Encontrada","Nombre","Descripción","País / Región","Sector","Etapa","Fundadores","Website","LinkedIn","Twitter / X","Fuente","Link Fuente","Score Relevancia","Notas"]

def get_sheet():
    creds_json = os.environ.get("GOOGLE_CREDENTIALS_JSON")
    if not creds_json:
        raise ValueError("Falta GOOGLE_CREDENTIALS_JSON")
    creds_dict = json.loads(creds_json)
    scopes = ["https://www.googleapis.com/auth/spreadsheets","https://www.googleapis.com/auth/drive"]
    creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
    client = gspread.authorize(creds)
    try:
        sheet = client.open(SHEET_NAME).sheet1
    except gspread.SpreadsheetNotFound:
        spreadsheet = client.create(SHEET_NAME)
        owner_email = os.environ.get("SHEET_OWNER_EMAIL","ariascampestre@gmail.com")
        spreadsheet.share(owner_email, perm_type="user", role="writer")
        sheet = spreadsheet.sheet1
        sheet.append_row(HEADERS)
        sheet.format("A1:N1", {"textFormat": {"bold": True}})
    return sheet

def get_existing_names(sheet):
    try:
        records = sheet.get_all_values()
        if len(records) <= 1:
            return set()
        return {row[1].lower().strip() for row in records[1:] if len(row) > 1}
    except:
        return set()

def save_to_sheet(sheet, startups, existing):
    added = 0
    for s in startups:
        name = s.get("nombre","").lower().strip()
        if not name or name in existing:
            continue
        row = [datetime.now(timezone.utc).strftime("%Y-%m-%d"),s.get("nombre",""),s.get("descripcion",""),s.get("pais",""),s.get("sector",""),s.get("etapa","Pre-seed / Seed"),s.get("fundadores",""),s.get("website",""),s.get("linkedin",""),s.get("twitter",""),s.get("fuente",""),s.get("link_fuente",""),s.get("score",""),s.get("notas","")]
        sheet.append_row(row)
        existing.add(name)
        added += 1
        time.sleep(0.5)
    return added

def detectar_pais(text):
    paises = {"colombia":"Colombia","bogotá":"Colombia","bogota":"Colombia","méxico":"México","mexico":"México","cdmx":"México","argentina":"Argentina","buenos aires":"Argentina","chile":"Chile","santiago":"Chile","perú":"Perú","peru":"Perú","lima":"Perú","uruguay":"Uruguay","ecuador":"Ecuador","bolivia":"Bolivia","costa rica":"Costa Rica","panama":"Panamá","venezuela":"Venezuela","guatemala":"Guatemala"}
    for kw, pais in paises.items():
        if kw in text:
            return pais
    return "LATAM"

def detectar_sector(text):
    sectores = {"fintech":["fintech","pagos","payment","banking","credito","wallet"],"edtech":["edtech","educación","educacion","learning"],"healthtech":["healthtech","salud","health","medical","telemedicina"],"agritech":["agritech","agricultura","agro","farming"],"logistics":["logística","logistica","delivery","envios","supply chain"],"saas":["saas","software","b2b","enterprise"],"ecommerce":["ecommerce","marketplace","tienda","retail"],"climatetech":["climate","sostenible","sustainable","green","energia"]}
    for sector, keywords in sectores.items():
        if any(kw in text for kw in keywords):
            return sector
    return "tech"

def calcular_score(text):
    score = 5
    if any(w in text for w in ["pre-seed","preseed","seed","early"]):
        score += 2
    if any(s in text for s in TARGET_SECTORS):
        score += 1
    if any(c in text for c in ["colombia","méxico","argentina","chile","mexico"]):
        score += 1
    if any(w in text for w in ["series b","series c","ipo","unicorn"]):
        score -= 3
    return max(1, min(10, score))

def fetch_google_news():
    import xml.etree.ElementTree as ET
    queries = ["startup LATAM seed funding 2025","startup latinoamerica pre-seed inversion","emprendimiento tecnologia Colombia Mexico Argentina Chile","startup fintech edtech latam funding","nueva startup latinoamerica tecnologia 2025"]
    results = []
    seen = set()
    for query in queries:
        url = f"https://news.google.com/rss/search?q={requests.utils.quote(query)}&hl=es&gl=US&ceid=US:es"
        try:
            resp = requests.get(url, timeout=10)
            root = ET.fromstring(resp.content)
            for item in root.findall(".//item")[:8]:
                title = item.findtext("title","")
                link = item.findtext("link","")
                desc = item.findtext("description","")
                pub = item.findtext("pubDate","")
                if title.lower() in seen:
                    continue
                seen.add(title.lower())
                text = f"{title} {desc}".lower()
                has_startup = any(w in text for w in ["startup","emprendimiento","fintech","edtech","saas"])
                has_latam = any(kw in text for kw in LATAM_KEYWORDS)
                if not (has_startup and has_latam):
                    continue
                results.append({"nombre":title[:100],"descripcion":desc[:250].replace("<b>","").replace("</b>",""),"pais":detectar_pais(text),"sector":detectar_sector(text),"etapa":"Pre-seed / Seed","fundadores":"","website":"","linkedin":"","twitter":"","fuente":"Google News","link_fuente":link,"score":calcular_score(text),"notas":f"Publicado: {pub[:16]}"})
        except Exception as e:
            print(f"Error News: {e}")
        time.sleep(1)
    print(f"Google News: {len(results)} artículos encontrados")
    return results

def fetch_producthunt():
    token = os.environ.get("PRODUCTHUNT_TOKEN")
    if not token:
        print("Sin token ProductHunt, saltando...")
        return []
    query = '{ posts(order: NEWEST, first: 50) { edges { node { id name tagline url website topics { edges { node { name } } } makers { edges { node { name twitterUsername } } } } } } }'
    try:
        resp = requests.post("https://api.producthunt.com/v2/api/graphql",json={"query":query},headers={"Authorization":f"Bearer {token}"},timeout=15)
        posts = resp.json().get("data",{}).get("posts",{}).get("edges",[])
    except Exception as e:
        print(f"Error ProductHunt: {e}")
        return []
    results = []
    for edge in posts:
        node = edge.get("node",{})
        name = node.get("name","")
        tagline = node.get("tagline","")
        topics = [t["node"]["name"] for t in node.get("topics",{}).get("edges",[])]
        makers = [m["node"]["name"] for m in node.get("makers",{}).get("edges",[])]
        text = f"{name} {tagline} {' '.join(topics)}".lower()
        if not any(kw in text for kw in LATAM_KEYWORDS):
            continue
        results.append({"nombre":name,"descripcion":tagline[:200],"pais":detectar_pais(text),"sector":topics[0] if topics else detectar_sector(text),"etapa":"Pre-seed / Seed","fundadores":", ".join(makers[:3]),"website":node.get("website",""),"linkedin":"","twitter":"","fuente":"ProductHunt","link_fuente":node.get("url",""),"score":calcular_score(text),"notas":f"Topics: {', '.join(topics[:4])}"})
    print(f"ProductHunt: {len(results)} startups LATAM")
    return results

def main():
    print(f"\n{'='*50}\n🚀 Latin Leap Dealflow Scraper\n📅 {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n{'='*50}\n")
    print("Conectando con Google Sheets...")
    sheet = get_sheet()
    existing = get_existing_names(sheet)
    print(f"Ya hay {len(existing)} startups en la base\n")
    all_startups = fetch_google_news() + fetch_producthunt()
    all_startups.sort(key=lambda x: x.get("score",0), reverse=True)
    print(f"\nTotal encontradas: {len(all_startups)}")
    added = save_to_sheet(sheet, all_startups, existing)
    print(f"\n{'='*50}\n✅ {added} startups NUEVAS agregadas\n{'='*50}\n")

if __name__ == "__main__":
    main()
