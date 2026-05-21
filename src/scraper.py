import os, json, time, requests, re
from datetime import datetime, timezone
import gspread
from google.oauth2.service_account import Credentials

SHEET_NAME = "Latin Leap - Dealflow Automatizado"
HEADERS = ["Fecha", "Nombre Startup", "Descripción", "País", "Sector", "Etapa", "Fundadores", "Twitter", "Website", "Fuente", "Link", "Score"]

SECTORES = {
    "fintech":["fintech","pagos","payment","neobank","lending","credito","wallet","banking","remesas"],
    "edtech":["edtech","educacion","educación","learning","escuela","curso"],
    "healthtech":["healthtech","salud","health","medico","telemedicina"],
    "agritech":["agritech","agricultura","agro","farming"],
    "logistics":["logistica","logística","delivery","envios","supply chain"],
    "saas/b2b":["saas","b2b","software","enterprise","erp","crm"],
    "ecommerce":["ecommerce","marketplace","tienda","retail"],
    "climatetech":["climate","sostenible","verde","green","energia renovable"],
    "proptech":["proptech","inmobiliaria","real estate","vivienda"],
}

PAISES = {
    "colombia":"Colombia","bogota":"Colombia","medellin":"Colombia","bogotá":"Colombia","medellín":"Colombia","cali":"Colombia",
    "mexico":"México","méxico":"México","cdmx":"México","monterrey":"México","guadalajara":"México",
    "argentina":"Argentina","buenos aires":"Argentina","córdoba":"Argentina","cordoba":"Argentina",
    "chile":"Chile","santiago":"Chile",
    "peru":"Perú","perú":"Perú","lima":"Perú",
    "uruguay":"Uruguay","montevideo":"Uruguay",
    "ecuador":"Ecuador","quito":"Ecuador","guayaquil":"Ecuador",
    "bolivia":"Bolivia","la paz":"Bolivia",
    "costa rica":"Costa Rica","san jose":"Costa Rica",
    "panama":"Panamá","panamá":"Panamá",
    "venezuela":"Venezuela","caracas":"Venezuela",
    "guatemala":"Guatemala","paraguay":"Paraguay",
}

def conectar_sheet():
    creds = Credentials.from_service_account_info(
        json.loads(os.environ["GOOGLE_CREDENTIALS_JSON"]),
        scopes=["https://www.googleapis.com/auth/spreadsheets","https://www.googleapis.com/auth/drive"]
    )
    client = gspread.authorize(creds)
    sheet = client.open(SHEET_NAME).sheet1
    primera = sheet.row_values(1)
    if not primera or primera[0] != "Fecha":
        sheet.clear()
        sheet.append_row(HEADERS)
        sheet.format("A1:L1", {"textFormat":{"bold":True},"backgroundColor":{"red":0.1,"green":0.4,"blue":0.2}})
    return sheet

def nombres_existentes(sheet):
    try:
        return {v.lower().strip() for v in sheet.col_values(2)[1:] if v}
    except:
        return set()

def detectar_pais(texto):
    texto = texto.lower()
    for kw, pais in PAISES.items():
        if kw in texto:
            return pais
    return None

def detectar_sector(texto):
    texto = texto.lower()
    for sector, palabras in SECTORES.items():
        if any(p in texto for p in palabras):
            return sector
    return "tech"

def score(texto, pais):
    s = 5
    if pais: s += 1
    t = texto.lower()
    if any(w in t for w in ["pre-seed","preseed","seed","raising","levantando","ronda"]): s += 2
    if any(w in t for w in ["saas","b2b","fintech","edtech","healthtech"]): s += 1
    if any(w in t for w in ["series b","series c","ipo","unicorn"]): s -= 4
    return max(1, min(10, s))

def guardar(sheet, startups, existentes):
    agregados = 0
    for s in startups:
        nombre = s.get("nombre","").strip()
        if not nombre or len(nombre) < 2 or nombre.lower() in existentes:
            continue
        sheet.append_row([
            datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            nombre, s.get("descripcion","")[:300],
            s.get("pais",""), s.get("sector",""), s.get("etapa","Pre-seed / Seed"),
            s.get("fundadores",""), s.get("twitter",""),
            s.get("website",""), s.get("fuente",""), s.get("link",""), s.get("score",5),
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
    # Buscar por tópicos relevantes para LATAM
    topics_queries = ["latin-america", "colombia", "mexico", "argentina", "chile", "brazil", "latam"]
    
    for topic in topics_queries:
        query = f"""
        {{
          topic(slug: "{topic}") {{
            posts(first: 20, order: NEWEST) {{
              edges {{
                node {{
                  name tagline url website
                  makers {{ edges {{ node {{ name twitterUsername headline }} }} }}
                  topics {{ edges {{ node {{ name }} }} }}
                }}
              }}
            }}
          }}
        }}
        """
        try:
            resp = requests.post(
                "https://api.producthunt.com/v2/api/graphql",
                json={"query": query},
                headers={"Authorization": f"Bearer {token}"},
                timeout=15
            )
            data = resp.json()
            topic_data = data.get("data", {}).get("topic")
            if not topic_data:
                continue
            posts = topic_data.get("posts", {}).get("edges", [])
            for edge in posts:
                node = edge.get("node", {})
                nombre = node.get("name", "")
                tagline = node.get("tagline", "")
                website = node.get("website", "") or ""
                link = node.get("url", "")
                makers = node.get("makers", {}).get("edges", [])
                fundadores = []
                twitters = []
                headlines = []
                for m in makers:
                    mn = m.get("node", {})
                    if mn.get("name"): fundadores.append(mn["name"])
                    if mn.get("twitterUsername"): twitters.append(f"@{mn['twitterUsername']}")
                    if mn.get("headline"): headlines.append(mn["headline"])
                texto = f"{nombre} {tagline} {' '.join(headlines)} {topic}".lower()
                pais = detectar_pais(texto) or "LATAM"
                sector = detectar_sector(texto)
                resultados.append({
                    "nombre": nombre,
                    "descripcion": tagline[:300],
                    "pais": pais,
                    "sector": sector,
                    "etapa": "Pre-seed / Seed",
                    "fundadores": ", ".join(fundadores[:3]),
                    "twitter": ", ".join(twitters[:3]),
                    "website": website,
                    "fuente": "ProductHunt",
                    "link": link,
                    "score": score(texto, pais),
                })
        except Exception as e:
            print(f"  PH {topic}: {e}")
        time.sleep(1)
    print(f"  ✅ ProductHunt: {len(resultados)} startups")
    return resultados

def buscar_github_founders():
    """Busca founders LATAM en GitHub que están construyendo startups"""
    print("🔍 GitHub founders LATAM...")
    resultados = []
    token = os.environ.get("GITHUB_TOKEN", "")
    headers = {"Authorization": f"token {token}"} if token else {}
    headers["Accept"] = "application/vnd.github.v3+json"
    
    # Buscar repositorios de startups/products en LATAM
    queries = [
        "startup colombia fintech in:readme",
        "startup mexico saas in:readme language:python language:javascript",
        "emprendimiento argentina tecnologia in:readme",
        "startup chile b2b saas in:readme",
        "startup peru fintech edtech in:readme",
        "latam startup seed in:readme",
    ]
    
    for q in queries:
        try:
            resp = requests.get(
                "https://api.github.com/search/repositories",
                params={"q": q, "sort": "updated", "order": "desc", "per_page": 10},
                headers=headers,
                timeout=10
            )
            if resp.status_code != 200:
                continue
            items = resp.json().get("items", [])
            for repo in items:
                nombre = repo.get("name", "").replace("-", " ").replace("_", " ").title()
                desc = repo.get("description", "") or ""
                owner = repo.get("owner", {})
                login = owner.get("login", "")
                link = repo.get("html_url", "")
                homepage = repo.get("homepage", "") or ""
                texto = f"{nombre} {desc} {q}".lower()
                pais = detectar_pais(texto)
                if not pais:
                    continue
                sector = detectar_sector(texto)
                resultados.append({
                    "nombre": nombre,
                    "descripcion": desc[:300],
                    "pais": pais,
                    "sector": sector,
                    "etapa": "Pre-seed",
                    "fundadores": login,
                    "twitter": "",
                    "website": homepage,
                    "fuente": "GitHub",
                    "link": link,
                    "score": score(texto, pais),
                })
        except Exception as e:
            print(f"  GH '{q[:30]}': {e}")
        time.sleep(1)
    print(f"  ✅ GitHub: {len(resultados)} proyectos")
    return resultados

def buscar_twitter_founders():
    """Busca founders LATAM anunciando sus startups en Twitter via Nitter (público)"""
    print("🔍 Twitter/X founders LATAM...")
    resultados = []
    
    searches = [
        ("startup colombia seed", "Colombia"),
        ("startup mexico pre-seed", "México"),
        ("startup argentina seed", "Argentina"),
        ("startup chile raising", "Chile"),
        ("emprendimiento fintech latam", "LATAM"),
        ("building startup latam b2b", "LATAM"),
        ("founder latam saas raising", "LATAM"),
    ]
    
    # Usar instancias públicas de Nitter
    nitter_instances = ["nitter.net", "nitter.it", "nitter.nl"]
    
    for query, pais_hint in searches:
        for instance in nitter_instances:
            try:
                url = f"https://{instance}/search?q={requests.utils.quote(query)}&f=tweets"
                resp = requests.get(url, timeout=8, 
                                   headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"})
                if resp.status_code != 200:
                    continue
                
                # Extraer tweets
                tweets = re.findall(r'class="tweet-content[^"]*"[^>]*>(.*?)</div>', resp.text, re.DOTALL)
                usernames = re.findall(r'class="username"[^>]*>@([^<]+)<', resp.text)
                
                for i, tweet in enumerate(tweets[:5]):
                    texto_limpio = re.sub(r'<[^>]+>', '', tweet).strip()
                    if len(texto_limpio) < 20:
                        continue
                    username = usernames[i] if i < len(usernames) else ""
                    texto_full = f"{texto_limpio} {pais_hint}".lower()
                    pais = detectar_pais(texto_full) or pais_hint
                    sector = detectar_sector(texto_full)
                    
                    # Extraer nombre de startup del tweet
                    nombre_match = re.search(r'(?:building|launching|lanzando|construyendo)\s+([A-Z][a-zA-Z]+(?:\s[A-Z][a-zA-Z]+)?)', tweet)
                    nombre = nombre_match.group(1) if nombre_match else f"Startup @{username}"
                    
                    resultados.append({
                        "nombre": nombre,
                        "descripcion": texto_limpio[:300],
                        "pais": pais,
                        "sector": sector,
                        "etapa": "Pre-seed",
                        "fundadores": username,
                        "twitter": f"@{username}",
                        "website": "",
                        "fuente": "Twitter/X",
                        "link": f"https://twitter.com/{username}",
                        "score": score(texto_full, pais),
                    })
                break  # Si funcionó un instance, no probar otros
            except Exception as e:
                continue
        time.sleep(1)
    
    print(f"  ✅ Twitter: {len(resultados)} founders")
    return resultados

def main():
    print(f"\n{'='*50}")
    print(f"🚀 Latin Leap Dealflow Scraper v3")
    print(f"📅 {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"{'='*50}\n")
    sheet = conectar_sheet()
    existentes = nombres_existentes(sheet)
    print(f"Base actual: {len(existentes)} startups\n")
    todos = []
    todos += buscar_producthunt()
    todos += buscar_github_founders()
    todos += buscar_twitter_founders()
    todos.sort(key=lambda x: x.get("score", 0), reverse=True)
    print(f"\nTotal encontradas: {len(todos)}")
    agregados = guardar(sheet, todos, existentes)
    print(f"\n{'='*50}")
    print(f"✅ {agregados} startups NUEVAS agregadas")
    print(f"{'='*50}\n")

if __name__ == "__main__":
    main()
