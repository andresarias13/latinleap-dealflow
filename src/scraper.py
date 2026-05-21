import os, json, time, requests, re
from datetime import datetime, timezone
import gspread
from google.oauth2.service_account import Credentials

SHEET_NAME = "Latin Leap - Dealflow Automatizado"
HEADERS = ["Fecha", "Nombre Startup", "Descripción", "País", "Sector", "Etapa", "Fundadores", "Twitter Founders", "Website", "Fuente", "Link", "Score"]

LATAM_KEYWORDS = ["colombia","mexico","méxico","argentina","chile","peru","perú","uruguay","ecuador","bolivia","costa rica","panama","panamá","venezuela","guatemala","latam","latin america","latinoamerica","latinoamérica","america latina","américa latina"]

SECTORES = {
    "fintech":["fintech","pagos","payment","neobank","lending","credito","wallet","banking","remesas"],
    "edtech":["edtech","educacion","educación","learning","escuela","curso"],
    "healthtech":["healthtech","salud","health","medico","telemedicina"],
    "agritech":["agritech","agricultura","agro","farming"],
    "logistics":["logistica","logística","delivery","envios","supply chain","transporte"],
    "saas/b2b":["saas","b2b","software","enterprise","erp","crm"],
    "ecommerce":["ecommerce","marketplace","tienda","retail"],
    "climatetech":["climate","sostenible","verde","green","energia renovable"],
    "proptech":["proptech","inmobiliaria","real estate","vivienda"],
}

def conectar_sheet():
    creds = Credentials.from_service_account_info(
        json.loads(os.environ["GOOGLE_CREDENTIALS_JSON"]),
        scopes=["https://www.googleapis.com/auth/spreadsheets","https://www.googleapis.com/auth/drive"]
    )
    client = gspread.authorize(creds)
    sheet = client.open(SHEET_NAME).sheet1
    if sheet.row_values(1) != HEADERS:
        sheet.clear()
        sheet.append_row(HEADERS)
        sheet.format("A1:L1", {"textFormat":{"bold":True},"backgroundColor":{"red":0.1,"green":0.4,"blue":0.2}})
    return sheet

def nombres_existentes(sheet):
    try:
        vals = sheet.col_values(2)
        return {v.lower().strip() for v in vals[1:] if v}
    except:
        return set()

def detectar_pais(texto):
    texto = texto.lower()
    mapa = {
        "colombia":"Colombia","bogota":"Colombia","medellin":"Colombia","bogotá":"Colombia",
        "mexico":"México","méxico":"México","cdmx":"México","monterrey":"México",
        "argentina":"Argentina","buenos aires":"Argentina",
        "chile":"Chile","santiago":"Chile",
        "peru":"Perú","perú":"Perú","lima":"Perú",
        "uruguay":"Uruguay","montevideo":"Uruguay",
        "ecuador":"Ecuador","quito":"Ecuador",
        "bolivia":"Bolivia","costa rica":"Costa Rica",
        "panama":"Panamá","panamá":"Panamá",
        "venezuela":"Venezuela","guatemala":"Guatemala",
    }
    for kw, pais in mapa.items():
        if kw in texto:
            return pais
    return None

def detectar_sector(texto):
    texto = texto.lower()
    for sector, palabras in SECTORES.items():
        if any(p in texto for p in palabras):
            return sector
    return "tech"

def calcular_score(texto, pais):
    score = 5
    if pais and pais != "LATAM": score += 1
    texto = texto.lower()
    if any(w in texto for w in ["pre-seed","preseed","seed","ronda","funding","raising","levantando"]):
        score += 2
    if any(w in texto for w in ["saas","b2b","fintech","edtech","healthtech"]):
        score += 1
    if any(w in texto for w in ["series b","series c","ipo","unicorn","unicornio"]):
        score -= 4
    return max(1, min(10, score))

def guardar(sheet, startups, existentes):
    agregados = 0
    for s in startups:
        nombre = s.get("nombre","").strip()
        if not nombre or nombre.lower() in existentes:
            continue
        sheet.append_row([
            datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            nombre,
            s.get("descripcion","")[:300],
            s.get("pais",""),
            s.get("sector",""),
            s.get("etapa","Pre-seed / Seed"),
            s.get("fundadores",""),
            s.get("twitter_founders",""),
            s.get("website",""),
            s.get("fuente",""),
            s.get("link",""),
            s.get("score",5),
        ])
        existentes.add(nombre.lower())
        agregados += 1
        time.sleep(0.4)
    return agregados

def buscar_producthunt():
    token = os.environ.get("PRODUCTHUNT_TOKEN")
    if not token:
        print("Sin token ProductHunt")
        return []
    
    print("🔍 ProductHunt...")
    resultados = []
    
    # Buscar posts recientes y filtrar LATAM
    query = """
    {
      posts(order: NEWEST, first: 100) {
        edges {
          node {
            name
            tagline
            description
            url
            website
            createdAt
            topics { edges { node { name } } }
            makers { 
              edges { 
                node { 
                  name 
                  twitterUsername
                  websiteUrl
                  headline
                } 
              } 
            }
          }
        }
      }
    }
    """
    
    try:
        resp = requests.post(
            "https://api.producthunt.com/v2/api/graphql",
            json={"query": query},
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            timeout=20
        )
        posts = resp.json().get("data",{}).get("posts",{}).get("edges",[])
    except Exception as e:
        print(f"  Error PH: {e}")
        return []

    for edge in posts:
        node = edge.get("node", {})
        nombre = node.get("name","")
        tagline = node.get("tagline","")
        desc = node.get("description","") or tagline
        website = node.get("website","") or ""
        link = node.get("url","")
        topics = [t["node"]["name"] for t in node.get("topics",{}).get("edges",[])]
        makers = node.get("makers",{}).get("edges",[])
        
        fundadores = []
        twitters = []
        founders_pais = []
        
        for m in makers:
            mn = m.get("node",{})
            fundadores.append(mn.get("name",""))
            if mn.get("twitterUsername"):
                twitters.append(f"@{mn['twitterUsername']}")
            headline = mn.get("headline","") or ""
            founders_pais.append(headline)
        
        # Texto completo para análisis
        texto_completo = f"{nombre} {tagline} {desc} {' '.join(topics)} {' '.join(founders_pais)}".lower()
        
        # Filtrar: debe mencionar LATAM
        pais = detectar_pais(texto_completo)
        if not pais:
            # También revisar si algún founder menciona LATAM en su bio
            for fp in founders_pais:
                pais = detectar_pais(fp)
                if pais:
                    break
        
        if not pais:
            continue
            
        # Filtrar: no debe ser empresa ya establecida (sin "series", "unicorn")
        if any(w in texto_completo for w in ["series b","series c","series d","ipo"]):
            continue

        sector = detectar_sector(texto_completo)
        score = calcular_score(texto_completo, pais)

        resultados.append({
            "nombre": nombre,
            "descripcion": tagline[:300],
            "pais": pais,
            "sector": sector,
            "etapa": "Pre-seed / Seed",
            "fundadores": ", ".join(filter(None, fundadores[:3])),
            "twitter_founders": ", ".join(twitters[:3]),
            "website": website,
            "fuente": "ProductHunt",
            "link": link,
            "score": score,
        })

    print(f"  ✅ {len(resultados)} startups LATAM en ProductHunt")
    return resultados

def buscar_noticias_inversion():
    """Busca noticias específicas de rondas de inversión en LATAM — leads concretos"""
    import xml.etree.ElementTree as ET
    print("🔍 Noticias de inversión LATAM...")
    resultados = []
    seen = set()
    
    # Queries muy específicos sobre rondas seed/pre-seed
    queries = [
        "startup colombia levantó ronda seed 2025",
        "startup mexico pre-seed inversion 2025",
        "startup argentina seed capital 2025",
        "startup chile levantó fondos 2025",
        "startup peru seed round 2025",
        "emprendimiento latinoamerica ronda inversion 2025",
        "fintech colombia seed 2025",
        "startup latam pre-seed raises 2025",
    ]
    
    for query in queries:
        url = f"https://news.google.com/rss/search?q={requests.utils.quote(query)}&hl=es-419&gl=CO&ceid=CO:es-419"
        try:
            resp = requests.get(url, timeout=10)
            root = ET.fromstring(resp.content)
            items = root.findall(".//item")
            
            for item in items[:5]:
                titulo = item.findtext("title","").strip()
                link = item.findtext("link","").strip()
                desc = item.findtext("description","").strip()
                pub = item.findtext("pubDate","")[:16]
                
                # Limpiar HTML
                desc_limpio = re.sub(r'<[^>]+>', '', desc).strip()
                
                # Deduplicar
                key = titulo[:50].lower()
                if key in seen:
                    continue
                seen.add(key)
                
                texto = f"{titulo} {desc_limpio}".lower()
                
                # Solo si es sobre una startup específica levantando capital
                es_inversion = any(w in texto for w in [
                    "levantó","levanto","raised","ronda","seed","pre-seed",
                    "millones","million","inversión","inversion","capital","funding"
                ])
                
                pais = detectar_pais(texto)
                
                if not es_inversion or not pais:
                    continue
                
                # Extraer nombre de startup del título (suele ser lo primero)
                # Ej: "Startup X levantó $2M en ronda seed"
                nombre_startup = titulo.split(" levantó")[0].split(" raised")[0].split(" closes")[0].strip()
                if len(nombre_startup) > 60:
                    nombre_startup = titulo[:60]
                
                sector = detectar_sector(texto)
                score = calcular_score(texto, pais)
                
                resultados.append({
                    "nombre": nombre_startup,
                    "descripcion": desc_limpio[:300],
                    "pais": pais,
                    "sector": sector,
                    "etapa": "Pre-seed / Seed",
                    "fundadores": "",
                    "twitter_founders": "",
                    "website": "",
                    "fuente": "Noticia inversión",
                    "link": link,
                    "score": score,
                    "notas": f"Pub: {pub}",
                })
        except Exception as e:
            print(f"  ⚠️ {query[:30]}: {e}")
        time.sleep(0.8)
    
    print(f"  ✅ {len(resultados)} noticias de inversión LATAM")
    return resultados

def main():
    print(f"\n{'='*50}")
    print(f"🚀 Latin Leap Dealflow Scraper")
    print(f"📅 {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"{'='*50}\n")

    sheet = conectar_sheet()
    existentes = nombres_existentes(sheet)
    print(f"Base actual: {len(existentes)} startups\n")

    todos = []
    todos += buscar_producthunt()
    todos += buscar_noticias_inversion()
    
    # Ordenar por score descendente
    todos.sort(key=lambda x: x.get("score", 0), reverse=True)
    
    print(f"\nTotal encontradas: {len(todos)}")
    agregados = guardar(sheet, todos, existentes)
    
    print(f"\n{'='*50}")
    print(f"✅ {agregados} startups NUEVAS agregadas")
    print(f"{'='*50}\n")

if __name__ == "__main__":
    main()
