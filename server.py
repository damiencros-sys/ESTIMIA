from datetime import datetime

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from pathlib import Path
import os, json, uuid, urllib.request, urllib.error, urllib.parse, mimetypes, re, math, io, csv, zipfile, sqlite3, tempfile, threading

BASE=Path(__file__).resolve().parent
DATA=BASE/"data"; DATA.mkdir(exist_ok=True)
# V14.29 : source unique de version — étiquette d'interface, titre et pieds de
# page Word/PDF en dérivent ; ne plus jamais écrire la version en dur ailleurs.
APP_VERSION='14.29'
app=FastAPI(title=f"ESTIM’IA V{APP_VERSION}",docs_url=None,redoc_url=None,openapi_url=None)
app.mount("/static",StaticFiles(directory=BASE/"static"),name="static")

# V14.19: credentials stay in Render environment variables, never in the ZIP.
import base64, secrets, time, hmac, hashlib
from collections import deque
from fastapi.responses import JSONResponse, HTMLResponse, RedirectResponse
_RATE_BUCKETS={};_RATE_LOCK=threading.Lock()
def _rate_allowed(key,limit,now=None):
    now=time.monotonic() if now is None else now
    with _RATE_LOCK:
        for old in list(_RATE_BUCKETS):
            if not _RATE_BUCKETS[old] or _RATE_BUCKETS[old][-1]<=now-60:del _RATE_BUCKETS[old]
        if key not in _RATE_BUCKETS and len(_RATE_BUCKETS)>=2000:return False
        bucket=_RATE_BUCKETS.setdefault(key,deque())
        while bucket and bucket[0]<=now-60:bucket.popleft()
        if len(bucket)>=limit:return False
        bucket.append(now);return True

def _access_config():
    return os.getenv('ESTIMIA_ACCESS_USER','damien'),os.getenv('ESTIMIA_ACCESS_PASSWORD',''),os.getenv('ESTIMIA_ALLOW_UNPROTECTED','')=='1'

SESSION_COOKIE='estimia_session'
REMEMBER_SECONDS=400*86400
def _session_key(user,password):
    return hashlib.sha256(('ESTIMIA-session-v1\0'+user+'\0'+password).encode()).digest()
def _session_token(user,password,duration,remember=False):
    payload=[user,int(time.time())+duration,secrets.token_hex(16)]+(['remembered'] if remember else [])
    body=base64.urlsafe_b64encode(json.dumps(payload,ensure_ascii=False).encode()).decode().rstrip('=')
    return body+'.'+hmac.new(_session_key(user,password),body.encode(),hashlib.sha256).hexdigest()
def _session_valid(token,user,password):
    try:
        if len(token)>2048:return False
        body,signature=token.split('.',1)
        expected=hmac.new(_session_key(user,password),body.encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature,expected):return False
        payload=json.loads(base64.urlsafe_b64decode(body+'='*(-len(body)%4)))
        if not isinstance(payload,list) or len(payload)not in (3,4) or len(payload)==4 and payload[3]!='remembered':return False
        name,expires,nonce=payload[:3]
        return name==user and type(expires)is int and time.time()<expires<=time.time()+REMEMBER_SECONDS+60 and isinstance(nonce,str) and len(nonce)==32
    except (ValueError,TypeError,UnicodeError):return False

def _session_remembered(token):
    try:
        body=token.split('.',1)[0];data=json.loads(base64.urlsafe_b64decode(body+'='*(-len(body)%4)))
        return isinstance(data,list) and ((len(data)==4 and data[3]=='remembered') or (len(data)==3 and type(data[1])is int and data[1]-time.time()>8*3600))
    except (ValueError,TypeError,UnicodeError):return False

def _login_page(user,message='',status=200):
    from html import escape
    page="""<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>Connexion ESTIM’IA</title><style>body{margin:0;background:#e8eee6;color:#203842;font:17px/1.5 system-ui;display:grid;place-items:center;min-height:100vh}main{box-sizing:border-box;background:#f3f5ed;border:1px solid #a6bcb0;border-radius:16px;padding:28px;width:min(94vw,440px)}h1{margin-top:0}label{display:block;margin:16px 0 6px}input:not([type=checkbox]){box-sizing:border-box;width:100%;padding:12px;font:inherit;background:#fff;border:1px solid #8da89a;border-radius:9px}button{width:100%;min-height:48px;font:700 17px system-ui;background:#215c49;color:white;border:0;border-radius:9px;margin-top:20px}label.remember{display:flex;align-items:center;gap:12px}input[type=checkbox]{width:24px;height:24px;flex-shrink:0}.error{color:#84251c;background:#fff0e9;padding:10px;border-radius:8px}.small{font-size:14px}</style></head><body><main><h1>ESTIM’IA</h1><p>Connexion à votre espace de travail</p>__MESSAGE__<form method="post" action="/auth/login" autocomplete="on" onsubmit="document.getElementById('password').type='password'"><label for="username">Identifiant</label><input id="username" name="username" autocomplete="username" value="__USER__" required maxlength="200"><label for="password">Mot de passe</label><input id="password" name="password" type="password" autocomplete="current-password" required minlength="10" maxlength="1024"><label class="remember"><input id="showPassword" type="checkbox" aria-controls="password" onchange="document.getElementById('password').type=this.checked?'text':'password'">Afficher le mot de passe</label><label class="remember"><input name="remember" type="checkbox" checked>Mémoriser ma connexion sur cet appareil</label><button type="submit">Se connecter</button></form><p><a href="/auth/help">Identifiants oubliés ?</a></p><p class="small">Connexion mémorisée renouvelée à chaque utilisation, sans coupure au bout de 30 jours. L’effacement des cookies, la navigation privée ou un changement d’identifiants peut demander une nouvelle connexion.</p><p class="small">Votre navigateur peut aussi proposer de mémoriser l’identifiant et le mot de passe dans son gestionnaire. Le mot de passe n’est pas enregistré dans les dossiers ESTIM’IA.</p></main></body></html>"""
    return HTMLResponse(page.replace('__USER__',escape(user,quote=True)).replace('__MESSAGE__','<p class="error" role="alert">'+escape(message)+'</p>' if message else ''),status_code=status,headers={'Cache-Control':'no-store','X-Robots-Tag':'noindex, nofollow','X-Frame-Options':'DENY','Referrer-Policy':'same-origin','X-Content-Type-Options':'nosniff'})

def _recovery_page():
    template=_login_page('');page=template.body.decode()
    content="""<main><h1>Retrouver l’accès</h1><p>Le mot de passe ESTIM’IA ne peut pas être affiché ici. Deux solutions sont disponibles.</p><h2>1. Gestionnaire du navigateur</h2><p>Recherchez l’adresse de votre site ESTIM’IA dans le gestionnaire de mots de passe du navigateur utilisé lors de la connexion. L’appareil peut demander votre code ou votre empreinte.</p><h2>2. Réinitialiser depuis Render</h2><ol><li>Ouvrez votre tableau de bord Render et connectez-vous au compte utilisé pour héberger ESTIM’IA.</li><li>Sélectionnez le service ESTIM’IA, puis <strong>Environment</strong>.</li><li>Retrouvez votre identifiant dans <strong>ESTIMIA_ACCESS_USER</strong> (damien par défaut).</li><li>Remplacez <strong>ESTIMIA_ACCESS_PASSWORD</strong> par un nouveau mot de passe de 10 caractères minimum.</li><li>Choisissez <strong>Save and deploy</strong>, attendez la fin du déploiement, puis revenez vous connecter.</li></ol><p><a href="https://dashboard.render.com" target="_blank" rel="noopener noreferrer">Ouvrir Render ↗</a> · <a href="https://render.com/docs/configure-environment-variables" target="_blank" rel="noopener noreferrer">Consulter la procédure officielle ↗</a></p><p>Le compte Render est distinct de l’accès à ESTIM’IA. Si son accès est également perdu, récupérez d’abord ce compte auprès de Render ou du fournisseur de connexion utilisé.</p><p>Changer le mot de passe invalide les connexions mémorisées sur tous les appareils. Cela ne supprime pas les dossiers ou photos locaux : ne videz pas les données du navigateur.</p><p class="small">Conservez l’accès à Render et une sauvegarde complète des dossiers dans un emplacement protégé. Aucun mot de passe ni lien de réinitialisation n’est envoyé par mail.</p><button type="button" onclick="window.print()">Imprimer cette procédure de secours</button><p><a href="/">Retour à la connexion</a></p></main>"""
    page=re.sub(r'<main>.*</main>',lambda m:content,page,flags=re.S).replace('<title>Connexion ESTIM’IA</title>','<title>Accès de secours ESTIM’IA</title>').replace('width:min(94vw,440px)','width:min(94vw,760px)').replace('</style>','h2{font-size:20px}li{margin:9px 0;overflow-wrap:anywhere}strong{overflow-wrap:anywhere}@media print{body{display:block;background:white;min-height:0}main{width:auto;border:0;padding:0}button{display:none}}</style>')
    return HTMLResponse(page,headers={'Cache-Control':'no-store','X-Robots-Tag':'noindex, nofollow','X-Frame-Options':'DENY','X-Content-Type-Options':'nosniff','Referrer-Policy':'same-origin'})

@app.middleware('http')
async def _access_guard(request,call_next):
    path=request.url.path
    def reply(message,code,challenge=False):
        headers={'Cache-Control':'no-store','X-Robots-Tag':'noindex, nofollow, noarchive'}
        if challenge:headers['WWW-Authenticate']='Basic realm="ESTIMIA", charset="UTF-8"'
        if code==429:headers['Retry-After']='60'
        return JSONResponse({'detail':message},status_code=code,headers=headers)
    if path=='/healthz':return Response('ok',media_type='text/plain',headers={'X-Robots-Tag':'noindex'})
    if path=='/robots.txt':return Response('User-agent: *\nDisallow: /\n',media_type='text/plain')
    if path=='/auth/help' and request.method=='GET':return _recovery_page()
    user,password,development=_access_config();peer=request.client.host if request.client else 'unknown'
    if not development and len(password)<10:return reply('Accès non configuré : définissez ESTIMIA_ACCESS_PASSWORD (10 caractères minimum) dans Render. Identifiant par défaut : damien.',503)
    if path=='/auth/login':
        if request.method=='GET':return _login_page(user)
        if request.method!='POST':return reply('Méthode non autorisée.',405)
        origin=request.headers.get('origin')
        if origin and origin.rstrip('/')!=str(request.base_url).rstrip('/'):return reply('Origine de requête non autorisée.',403)
        length=request.headers.get('content-length','')
        if not length.isdigit() or int(length)>8192:return reply('Formulaire de connexion non valide.',413)
        if not _rate_allowed(('login',peer),10):return reply('Trop de tentatives. Réessayez dans une minute.',429)
        form=await request.form();given_user=str(form.get('username',''));given_password=str(form.get('password',''))
        if len(password)<10 or not(secrets.compare_digest(given_user.encode(),user.encode()) and secrets.compare_digest(given_password.encode(),password.encode())):return _login_page(user,'Identifiant ou mot de passe incorrect.',401)
        duration=REMEMBER_SECONDS if form.get('remember') else 8*3600
        response=RedirectResponse('/',status_code=303,headers={'Cache-Control':'no-store','X-Robots-Tag':'noindex'})
        response.set_cookie(SESSION_COOKIE,_session_token(user,password,duration,remember=bool(form.get('remember'))),max_age=duration if form.get('remember') else None,secure=True,httponly=True,samesite='lax',path='/')
        return response
    if path=='/auth/logout':
        if request.method!='POST':return reply('Méthode non autorisée.',405)
        origin=request.headers.get('origin')
        if origin and origin.rstrip('/')!=str(request.base_url).rstrip('/'):return reply('Origine de requête non autorisée.',403)
        response=RedirectResponse('/',status_code=303,headers={'Cache-Control':'no-store'})
        response.delete_cookie(SESSION_COOKIE,path='/',secure=True,httponly=True,samesite='lax');return response
    if not development and not _session_valid(request.cookies.get(SESSION_COOKIE,''),user,password):
        if path=='/' and request.method=='GET':return _login_page(user)
        return reply('Connexion requise. Ouvrez ESTIM’IA pour vous connecter.',401)
    if request.method in ('POST','PUT','PATCH','DELETE'):
        origin=request.headers.get('origin')
        if origin and origin.rstrip('/')!=str(request.base_url).rstrip('/'):return reply('Origine de requête non autorisée.',403)
        length=request.headers.get('content-length','')
        if length and (not length.isdigit() or int(length)>100*1024*1024):return reply('Requête trop volumineuse (100 Mo maximum).',413)
        if not length:return reply('Taille du contenu requise pour cette opération.',411)
    if path.startswith('/api/'):
        heavy=path in ('/api/pdf','/api/word') or 'import' in path
        if not _rate_allowed(('all',),240) or not _rate_allowed(('api',peer),120) or heavy and not _rate_allowed(('heavy',peer),20):return reply('Limite de requêtes atteinte. Réessayez dans une minute.',429)
    response=await call_next(request)
    current_token=request.cookies.get(SESSION_COOKIE,'')
    if not development and _session_valid(current_token,user,password) and _session_remembered(current_token):
        response.set_cookie(SESSION_COOKIE,_session_token(user,password,REMEMBER_SECONDS,remember=True),max_age=REMEMBER_SECONDS,secure=True,httponly=True,samesite='lax',path='/')
    response.headers['Cache-Control']='no-store, no-cache, must-revalidate'
    response.headers['X-Robots-Tag']='noindex, nofollow, noarchive'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Referrer-Policy']='same-origin'
    response.headers['X-Frame-Options']='SAMEORIGIN'
    return response

@app.get("/")
def home():
    # V14.29 : l'étiquette de version vient d'APP_VERSION, source unique.
    page=(BASE/"static"/"index.html").read_text(encoding="utf-8")
    page=re.sub(r'(class="estVersion">)V[0-9.]+(<)',r'\g<1>V'+APP_VERSION+r'\g<2>',page,count=1)
    return HTMLResponse(page,headers={"Cache-Control":"no-store, no-cache, must-revalidate", "Pragma":"no-cache"})


def get_json(url, timeout=20):
    req=urllib.request.Request(url,headers={"User-Agent":"ESTIMIA/10"})
    with urllib.request.urlopen(req,timeout=timeout) as r:
        return json.loads(r.read())

@app.get("/api/geocode")
def geocode(q:str, postcode:str="", city:str="", citycode:str=""):
    """Vérification stricte dans le référentiel national d'adresse alimenté par les BAL.
    Une réponse située dans une autre commune n'est jamais renvoyée.
    """
    q=q.strip(); postcode=postcode.strip(); city=city.strip(); citycode=citycode.strip()
    if len(q)<3: return {"results":[]}
    params={"q":q,"limit":15}
    if postcode: params["postcode"]=postcode
    if citycode: params["citycode"]=citycode
    url="https://data.geopf.fr/geocodage/search/?"+urllib.parse.urlencode(params)
    try:
        data=get_json(url); out=[]; wanted_city=_norm_name(city)
        for f in data.get("features",[]):
            pr=f.get("properties",{}); pc=str(pr.get("postcode") or "")
            cc=str(pr.get("citycode") or pr.get("city_code") or "")
            cn=pr.get("city") or pr.get("municipality") or ""
            if isinstance(cn,list): cn=cn[0] if cn else ""
            if isinstance(pc,list): pc=pc[0] if pc else ""
            if isinstance(cc,list): cc=cc[0] if cc else ""
            # Verrou commune : aucune proposition hors commune/CP demandé.
            if citycode and cc != citycode: continue
            if postcode and pc != postcode: continue
            if wanted_city and _norm_name(str(cn)) != wanted_city: continue
            out.append({
                "label":pr.get("label") or pr.get("name") or "", "postcode":pc,
                "city":cn, "citycode":cc, "score":pr.get("score"),
                "parcels":pr.get("cad_parcelles") or pr.get("parcelles") or [],
                "coordinates":(f.get("geometry") or {}).get("coordinates"),
                "type":pr.get("type") or "", "housenumber":pr.get("housenumber") or "", "street":pr.get("street") or ""
            })
        return {"results":out}
    except Exception:
        raise HTTPException(502,"Le service public d'adresses ne répond pas pour le moment.")


def _norm_name(s):
    import unicodedata
    s=unicodedata.normalize("NFD",s or "")
    s="".join(c for c in s if unicodedata.category(c)!="Mn").lower()
    return re.sub(r"[^a-z0-9]+"," ",s).strip()

def _resolve_commune(q):
    q=(q or "").strip()
    if re.fullmatch(r"\d{5}",q): return {"name":q,"code":q,"postcode":""}
    mcp=re.search(r"\b(\d{5})\b",q); cp=mcp.group(1) if mcp else ""
    wanted=re.sub(r"\b\d{5}\b"," ",q).strip(" ,.-")
    if cp:
        try:
            rows=get_json(f"https://apicarto.ign.fr/api/codes-postaux/communes/{cp}")
            if isinstance(rows,dict): rows=rows.get("communes") or rows.get("results") or []
            nw=_norm_name(wanted); choices=[]
            for row in rows or []:
                name=row.get("nomCommune") or row.get("nom") or row.get("libelle") or row.get("name") or ""
                code=row.get("codeCommune") or row.get("code_insee") or row.get("insee") or row.get("code") or ""
                if name and code:
                    score=4 if _norm_name(name)==nw else (2 if nw and (nw in _norm_name(name) or _norm_name(name) in nw) else 0)
                    choices.append((score,{"name":name,"code":str(code),"postcode":cp}))
            if choices:
                choices.sort(key=lambda x:x[0],reverse=True)
                if choices[0][0]>0 or len(choices)==1:return choices[0][1]
        except Exception: pass
    for query in [q,wanted]:
        if not query: continue
        try:
            u="https://data.geopf.fr/geocodage/search/?"+urllib.parse.urlencode({"q":query,"limit":10})
            fs=get_json(u).get("features",[]); nw=_norm_name(wanted or query); choices=[]
            for f in fs:
                pr=f.get("properties",{})
                code=pr.get("citycode") or pr.get("city_code") or ""
                name=pr.get("city") or pr.get("municipality") or pr.get("name") or ""
                pc=pr.get("postcode") or cp or ""
                if isinstance(name,list): name=name[0] if name else ""
                if isinstance(code,list): code=code[0] if code else ""
                if isinstance(pc,list): pc=pc[0] if pc else ""
                if not name or not code: continue
                score=4 if _norm_name(name)==nw else (2 if nw and (nw in _norm_name(name) or _norm_name(name) in nw) else 0)
                if cp and str(pc)==cp: score+=3
                choices.append((score,{"name":name,"code":str(code),"postcode":str(pc)}))
            if choices:
                choices.sort(key=lambda x:x[0],reverse=True); return choices[0][1]
        except Exception: pass
    return None

@app.get("/api/commune")
def commune_lookup(q:str):
    return {"result":_resolve_commune(q)}


def _section_candidates(section:str):
    s=re.sub(r"[^A-Za-z0-9]","",(section or "").upper().strip())
    if not s:return []
    vals=[]
    if len(s)==1 and s.isalpha(): vals.append("0"+s)
    if s.isdigit(): vals.append(s.zfill(2))
    vals.append(s)
    return list(dict.fromkeys(vals))

def _fetch_parcel(code_insee:str, section:str, numero:str):
    no=re.sub(r"\D","",str(numero or "")).zfill(4)
    if not no.strip("0"): raise HTTPException(400,"Numéro de parcelle invalide.")
    had_response=False; last_error=None
    for sec in _section_candidates(section):
        for source in ("PCI",None):
            params={"code_insee":code_insee,"section":sec,"numero":no}
            if source:params["source_ign"]=source
            try:
                d=get_json("https://apicarto.ign.fr/api/cadastre/parcelle?"+urllib.parse.urlencode(params));had_response=True
                fs=d.get("features",[])
                if fs:return fs[0],sec,no
            except Exception as e:last_error=e
    if not had_response and last_error:raise last_error
    return None,(_section_candidates(section) or [section])[0],no

@app.get("/api/cadastre")
def cadastre(commune:str, section:str, numero:str):
    commune=commune.strip()
    resolved={"name":commune,"code":commune,"postcode":""} if re.fullmatch(r"\d{5}",commune) else _resolve_commune(commune)
    if not resolved or not resolved.get("code"):raise HTTPException(400,"Commune non reconnue.")
    code_insee=str(resolved["code"]);commune_name=resolved.get("name") or commune
    try:
        f,sec_api,no=_fetch_parcel(code_insee,section,numero);display_sec=re.sub(r"^0(?=[A-Z]$)","",sec_api)
        if not f:return {"found":False,"commune":commune_name,"code_insee":code_insee,"section":display_sec,"numero":no}
        return {"found":True,"commune":commune_name,"code_insee":code_insee,"section":display_sec,"numero":no,"properties":f.get("properties",{}),"geometry":f.get("geometry")}
    except HTTPException:raise
    except Exception:raise HTTPException(502,"Le service cadastral officiel est momentanément indisponible. Réessaie dans quelques secondes.")

def _parcel_feature(commune:str, section:str, numero:str):
    commune=(commune or "").strip()
    resolved={"name":commune,"code":commune,"postcode":""} if re.fullmatch(r"\d{5}",commune) else _resolve_commune(commune)
    if not resolved or not resolved.get("code"):raise HTTPException(400,"Commune non reconnue.")
    code_insee=str(resolved["code"]);commune_name=resolved.get("name") or commune
    f,sec_api,no=_fetch_parcel(code_insee,section,numero);display_sec=re.sub(r"^0(?=[A-Z]$)","",sec_api)
    return f,commune_name,code_insee,display_sec,no

@app.get('/api/cadastre/point')
def cadastre_point(commune:str, lon:float, lat:float):
    """Parcelles contenant le point d'adresse, sans recherche du voisin le plus proche."""
    import math
    from shapely.geometry import Point,shape
    from shapely.validation import make_valid
    if not math.isfinite(lon) or not math.isfinite(lat) or not -180<=lon<=180 or not -90<=lat<=90:
        raise HTTPException(400,'Coordonnées invalides.')
    resolved=_resolve_commune(commune)
    if not resolved or not re.fullmatch(r'\d{5}',str(resolved.get('code',''))):raise HTTPException(400,'Commune non reconnue.')
    code=str(resolved['code']);point=Point(lon,lat)
    params={'geom':json.dumps({'type':'Point','coordinates':[lon,lat]},separators=(',',':')),'source_ign':'PCI'}
    try:data=get_json('https://apicarto.ign.fr/api/cadastre/parcelle?'+urllib.parse.urlencode(params))
    except Exception:raise HTTPException(502,'La recherche cadastrale officielle depuis l’adresse est indisponible. Réessayez ou renseignez les références manuellement.')
    refs={}
    for f in data.get('features',[]):
        pr=f.get('properties') or {};feature_code=str(pr.get('code_insee') or str(pr.get('code_dep') or '')+str(pr.get('code_com') or ''))
        if feature_code!=code:continue
        try:
            polygon=make_valid(shape(f.get('geometry')))
            if polygon.is_empty or polygon.geom_type not in ('Polygon','MultiPolygon') or polygon.area<=0 or not polygon.covers(point):continue
        except Exception:continue
        section=str(pr.get('section') or '').upper();numero=str(pr.get('numero') or '')
        if not re.fullmatch(r'[0-9A-Z]{1,3}',section) or not re.fullmatch(r'\d{1,4}',numero):continue
        if int(numero)<=0:continue
        section=re.sub(r'^0(?=[A-Z]$)','',section);numero=str(int(numero))
        refs[(section,numero)]={'section':section,'numero':numero,'id':str(pr.get('id') or pr.get('idu') or ''),'found':True}
    return {'commune':resolved.get('name') or commune,'code_insee':code,'parcels':list(refs.values()),
            'status':'unique' if len(refs)==1 else 'ambiguous' if refs else 'not_found',
            'source':'IGN API Carto — Parcellaire Express PCI','source_url':'https://apicarto.ign.fr/api/doc/cadastre',
            'message':'Parcelle(s) contenant le point de l’adresse. Le rattachement au bien et les éventuelles autres parcelles doivent être confirmés ; ce résultat ne détermine pas les lots de copropriété.'}

def _geom_rings(g):
    if not g:return []
    c=g.get("coordinates") or []
    if g.get("type")=="Polygon": return c
    if g.get("type")=="MultiPolygon":
        out=[]
        for poly in c: out.extend(poly)
        return out
    return []

@app.get("/api/cadastre/plan")
def cadastre_plan(commune:str, section:str, numero:str):
    try:
        f,name,code,sec,no=_parcel_feature(commune,section,numero)
        if not f: raise HTTPException(404,"Parcelle non trouvée.")
        rings=_geom_rings(f.get("geometry")); pts=[p for ring in rings for p in ring if isinstance(p,list) and len(p)>=2]
        if not pts: raise HTTPException(404,"Géométrie cadastrale indisponible.")
        xs=[float(p[0]) for p in pts]; ys=[float(p[1]) for p in pts]
        xmin,xmax=min(xs),max(xs); ymin,ymax=min(ys),max(ys); dx=max(xmax-xmin,1e-9); dy=max(ymax-ymin,1e-9)
        W,H,P=900,520,45; scale=min((W-2*P)/dx,(H-2*P)/dy)
        def xy(p): return f"{P+(float(p[0])-xmin)*scale:.1f},{H-P-(float(p[1])-ymin)*scale:.1f}"
        paths=["M "+" L ".join(xy(p) for p in ring)+" Z" for ring in rings if len(ring)>=3]
        label=f"{name} - Section {sec} - Parcelle {int(no)}"; path_data=" ".join(paths)
        svg=("<svg xmlns='http://www.w3.org/2000/svg' width='900' height='520' viewBox='0 0 900 520'>"
             "<rect width='100%' height='100%' fill='white'/>"
             f"<text x='45' y='28' font-family='Arial,sans-serif' font-size='18' font-weight='700'>{label}</text>"
             f"<path d='{path_data}' fill='#f4f4f4' stroke='#222' stroke-width='3'/>"
             "<text x='45' y='505' font-family='Arial,sans-serif' font-size='12'>Contour cadastral officiel IGN - representation indicative</text></svg>")
        return Response(content=svg,media_type="image/svg+xml",headers={"Cache-Control":"no-store"})
    except HTTPException: raise
    except Exception: raise HTTPException(502,"Impossible de générer le plan cadastral pour le moment.")

def _lonlat_points(geometry):
    rings=_geom_rings(geometry)
    return [(float(p[0]),float(p[1])) for ring in rings for p in ring if isinstance(p,list) and len(p)>=2]

def _tile_xy(lon,lat,z):
    lat=max(min(lat,85.05112878),-85.05112878)
    n=2**z
    x=(lon+180.0)/360.0*n
    y=(1.0-math.asinh(math.tan(math.radians(lat)))/math.pi)/2.0*n
    return x,y

def _mercator(lon,lat):
    lat=max(min(float(lat),85.05112878),-85.05112878); lon=float(lon)
    R=6378137.0
    return R*math.radians(lon), R*math.log(math.tan(math.pi/4+math.radians(lat)/2))

def _context_map_png(commune,section,numero,width=760,height=520):
    from PIL import Image, ImageDraw
    f,name,code,sec,no=_parcel_feature(commune,section,numero)
    if not f: raise HTTPException(404,"Parcelle non trouvée.")
    geom=f.get("geometry"); rings=_geom_rings(geom)
    mpts=[_mercator(p[0],p[1]) for ring in rings for p in ring if len(p)>=2]
    if not mpts: raise HTTPException(404,"Géométrie cadastrale indisponible.")
    xs=[p[0] for p in mpts]; ys=[p[1] for p in mpts]
    cx=(min(xs)+max(xs))/2; cy=(min(ys)+max(ys))/2
    span=max(max(xs)-min(xs),max(ys)-min(ys),55.0)*5.0
    # Emprise contextuelle, avec correction du ratio de l'image.
    aspect=width/height
    half_y=span/2; half_x=half_y*aspect
    bbox=(cx-half_x,cy-half_y,cx+half_x,cy+half_y)
    layers="AMORCES_CAD,LIEUDIT,CP.CadastralParcel,SUBFISCAL,CLOTURE,DETAIL_TOPO,HYDRO,VOIE_COMMUNICATION,BU.Building,BORNE_REPERE"
    params={"service":"WMS","version":"1.3","request":"GetMap","layers":layers,"styles":"",
            "format":"image/png","crs":"EPSG:3857","bbox":",".join(f"{v:.3f}" for v in bbox),
            "width":str(width),"height":str(height),"language":"fre"}
    url=f"https://inspire.cadastre.gouv.fr/scpc/{code}.wms?"+urllib.parse.urlencode(params)
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"ESTIMIA/13.8"})
        with urllib.request.urlopen(req,timeout=20) as r:
            raw=r.read(); ctype=r.headers.get("Content-Type","")
        if "image" not in ctype.lower(): raise ValueError("Réponse WMS non image")
        out=Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception:
        raise HTTPException(502,"Le plan cadastral officiel DGFiP est momentanément indisponible.")
    draw=ImageDraw.Draw(out,"RGBA")
    xmin,ymin,xmax,ymax=bbox
    def px(pt):
        x,y=_mercator(pt[0],pt[1])
        return ((x-xmin)/(xmax-xmin)*width, height-(y-ymin)/(ymax-ymin)*height)
    for ring in rings:
        poly=[px(p) for p in ring if len(p)>=2]
        if len(poly)>=3: draw.polygon(poly,fill=(255,35,35,55),outline=(235,0,0,255),width=4)
    mx=(cx-xmin)/(xmax-xmin)*width; my=height-(cy-ymin)/(ymax-ymin)*height
    draw.ellipse((mx-10,my-10,mx+10,my+10),fill=(35,190,70,255),outline=(255,255,255,255),width=3)
    draw.rectangle((0,height-28,width,height),fill=(255,255,255,225))
    draw.text((8,height-22),f"{name} - Section {sec} - Parcelle {int(no)} | Plan cadastral officiel DGFiP",fill=(20,20,20,255))
    bio=io.BytesIO(); out.save(bio,format="PNG",optimize=True); bio.seek(0)
    return bio,name,code,sec,no


def _multi_context_map_png(commune, refs, width=760, height=520):
    from PIL import Image, ImageDraw
    refs=[x for x in refs if x.get("section") and x.get("numero")]
    if not refs: raise HTTPException(400,"Aucune parcelle fournie.")
    features=[]; commune_name=""; code_insee=""
    for ref in refs:
        f,name,code,sec,no=_parcel_feature(commune,ref["section"],ref["numero"])
        if not f: raise HTTPException(404,f"Parcelle {sec} {int(no)} non trouvée.")
        commune_name=commune_name or name; code_insee=code_insee or code
        features.append((f,sec,no))
    all_m=[]
    for f,sec,no in features:
        for ring in _geom_rings(f.get("geometry")):
            all_m.extend(_mercator(p[0],p[1]) for p in ring if len(p)>=2)
    if not all_m: raise HTTPException(404,"Géométrie cadastrale indisponible.")
    xs=[p[0] for p in all_m]; ys=[p[1] for p in all_m]
    cx=(min(xs)+max(xs))/2; cy=(min(ys)+max(ys))/2
    span=max(max(xs)-min(xs),max(ys)-min(ys),55.0)*1.55
    aspect=width/height; half_y=span/2; half_x=max(span*aspect/2,(max(xs)-min(xs))*0.65)
    half_y=max(half_y,(max(ys)-min(ys))*0.65)
    bbox=(cx-half_x,cy-half_y,cx+half_x,cy+half_y)
    layers="AMORCES_CAD,LIEUDIT,CP.CadastralParcel,SUBFISCAL,CLOTURE,DETAIL_TOPO,HYDRO,VOIE_COMMUNICATION,BU.Building,BORNE_REPERE"
    params={"service":"WMS","version":"1.3","request":"GetMap","layers":layers,"styles":"",
            "format":"image/png","crs":"EPSG:3857","bbox":",".join(f"{v:.3f}" for v in bbox),
            "width":str(width),"height":str(height),"language":"fre"}
    url=f"https://inspire.cadastre.gouv.fr/scpc/{code_insee}.wms?"+urllib.parse.urlencode(params)
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"ESTIMIA/13.36"})
        with urllib.request.urlopen(req,timeout=20) as r:
            raw=r.read(); ctype=r.headers.get("Content-Type","")
        if "image" not in ctype.lower(): raise ValueError("Réponse WMS non image")
        out=Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception:
        raise HTTPException(502,"Le plan cadastral officiel DGFiP est momentanément indisponible.")
    draw=ImageDraw.Draw(out,"RGBA"); xmin,ymin,xmax,ymax=bbox
    def px(pt):
        x,y=_mercator(pt[0],pt[1])
        return ((x-xmin)/(xmax-xmin)*width, height-(y-ymin)/(ymax-ymin)*height)
    for idx,(f,sec,no) in enumerate(features,1):
        centers=[]
        for ring in _geom_rings(f.get("geometry")):
            poly=[px(p) for p in ring if len(p)>=2]
            if len(poly)>=3:
                draw.polygon(poly,fill=(255,35,35,62),outline=(220,0,0,255),width=4)
                centers.extend(poly)
        if centers:
            mx=sum(p[0] for p in centers)/len(centers); my=sum(p[1] for p in centers)/len(centers)
            label=f"{sec} {int(no)}"
            draw.ellipse((mx-11,my-11,mx+11,my+11),fill=(35,170,70,255),outline=(255,255,255,255),width=2)
            draw.text((mx+14,my-8),label,fill=(15,60,25,255),stroke_width=2,stroke_fill=(255,255,255,240))
    refs_label=" • ".join(f"{sec} {int(no)}" for _,sec,no in features)
    draw.rectangle((0,height-30,width,height),fill=(255,255,255,230))
    draw.text((8,height-23),f"{commune_name} — {refs_label} | Plan cadastral officiel DGFiP",fill=(20,20,20,255))
    bio=io.BytesIO(); out.save(bio,format="PNG",optimize=True); bio.seek(0)
    return bio,commune_name,code_insee

@app.get("/api/cadastre/multi-map.png")
def cadastre_multi_map(commune:str, refs:str):
    parsed=[]
    for token in refs.split(","):
        token=token.strip()
        m=re.fullmatch(r"([A-Za-z0-9]{1,3})\s*:\s*(\d{1,4})",token)
        if m: parsed.append({"section":m.group(1).upper(),"numero":m.group(2)})
    bio,_,_=_multi_context_map_png(commune,parsed)
    return StreamingResponse(bio,media_type="image/png",headers={"Cache-Control":"no-store"})

@app.get("/api/cadastre/map.png")
def cadastre_context_map(commune:str, section:str, numero:str):
    bio,_,_,_,_=_context_map_png(commune,section,numero)
    return StreamingResponse(bio,media_type="image/png",headers={"Cache-Control":"no-store"})

class WordPayload(BaseModel):
    owners:list=[]
    owner:str=""
    phone:str=""
    address:str=""
    commune:str=""
    section:str=""
    parcel:str=""
    property_type:str=""
    surface:str=""
    surface_carrez:str=""
    sections:list=[]
    parcels:list=[]
    facts:str=""
    photos:list=[]
    generated_date:str=""
    branding:dict={}
    client_conclusion:str=""
    theme_color:str=""
    estimation:dict={}
    annonces:list=[]
    roques_annonces:list=[]
    advisor:dict={}
    argumentaire:dict={}

def _dossier_owner_names(p):
    names=[]
    for owner in p.owners:
        if not isinstance(owner,dict):continue
        name=' '.join(x for x in [str(owner.get('nom') or '').strip().upper(),str(owner.get('prenom') or '').strip()] if x)
        if name:names.append(name)
    return ' ; '.join(names) if names else p.owner

def _property_color(t):
    s=(t or "").lower()
    if any(x in s for x in ["appartement","studio"]): return "2563A6"
    if "terrain" in s: return "B7791F"
    if "immeuble" in s: return "8B2F45"
    if any(x in s for x in ["local","commerce","commercial","professionnel","bureau"]): return "7651A8"
    if any(x in s for x in ["garage","parking","box"]): return "64748B"
    if any(x in s for x in ["maison","villa","pavillon"]): return "2F7D5A"
    return "49697D"


def _dossier_color(p):
    value=str(p.theme_color or '').lstrip('#')
    return value.upper() if re.fullmatch(r'[0-9a-fA-F]{6}',value) else _property_color(p.property_type)

def _export_segments(value):
    raw=str(value or '');last=0;segments=[]
    for m in re.finditer(r'https?://[^\s<>"\']+',raw):
        if m.start()>last:segments.append(('text',raw[last:m.start()]))
        segments.append(('url',m.group(0)));last=m.end()
    if last<len(raw):segments.append(('text',raw[last:]))
    return segments

def _cover_address_lines(p):
    address=p.address.strip();city=p.commune.strip()
    return [v for v in [address,city if city and _market_city_key(city) not in _market_city_key(address) else ''] if v]

def _brand_photo(p,key):
    return _dossier_photos([{'data':p.branding.get(key,'')}])


def _export_market_images(annonces):
    # Télécharger seulement les photos des catalogues connus et vérifier chaque redirection.
    from concurrent.futures import ThreadPoolExecutor
    from PIL import Image
    def allowed_image(url):
        parsed=urllib.parse.urlsplit(url)
        hosts=('roquesimmobilie.staticlbi.com','www.roques-immobilier.com','images.iadfrance.fr','cdn.safti.fr','photo.superimmo.com','file.bienici.com','storage.gra.cloud.ovh.net',
            'image.hestia.immo','images.playiad.com','img.netty.immo','photos.exportadapt.com','photos.ubiflow.net','yxnwgqqvrnmyhrxcaatb.supabase.co')
        host=parsed.hostname or ''
        return parsed.scheme=='https' and parsed.port in (None,443) and (host in hosts or host.endswith('.staticlbi.com'))
    class SafeRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,headers,newurl):
            if not allowed_image(newurl):return None
            return super().redirect_request(req,fp,code,msg,headers,newurl)
    def load(item):
        try:
            url=str(item.get('photo','')); parsed=urllib.parse.urlsplit(url)
            if not allowed_image(url):return None
            opener=urllib.request.build_opener(SafeRedirect())
            with opener.open(urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=8) as response:
                raw=response.read(8_000_001)
            if len(raw)>8_000_000:return None
            im=Image.open(io.BytesIO(raw));im.thumbnail((1000,750));im=im.convert('RGB')
            out=io.BytesIO();im.save(out,format='JPEG',quality=82);return out.getvalue()
        except Exception:return None
    with ThreadPoolExecutor(max_workers=4) as pool:return list(pool.map(load,annonces[:6]))

def _dossier_photos(items):
    import base64
    from PIL import Image
    valid=[]
    for item in items[:30]:
        try:
            raw=base64.b64decode(str(item.get('data','')).split(',',1)[1],validate=True)
            if len(raw)>12_000_000:continue
            with Image.open(io.BytesIO(raw)) as im:
                w,h=im.size;im.verify()
            if w<=0 or h<=0:continue
            valid.append((str(item.get('name') or ''),raw,w,h))
        except Exception:continue
    return valid

def _dossier_advisor(p):
    return [str(p.advisor.get(k) or default) for k,default in [('name','Damien CROS'),('agency','Agence ROQUES IMMOBILIER'),('phone','06 66 87 24 46')]]

def _clean_export_text(value):
    if isinstance(value,str):
        return re.sub(r'\$?\s*(\d+(?:[.,]\d+)?)\s*~?\s*m\s*\^\s*\{?2\}?\s*\$?',lambda m:m.group(1).replace('.',',')+' m²',value)
    if isinstance(value,list):return [_clean_export_text(v) for v in value]
    if isinstance(value,dict):return {k:_clean_export_text(v) for k,v in value.items()}
    return value

def _clean_export_payload(p):
    return WordPayload(**_clean_export_text(p.model_dump() if hasattr(p,'model_dump') else p.dict()))

@app.post("/api/word")
def word_export(p:WordPayload):
    p=_clean_export_payload(p)
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    doc=Document()
    sec=doc.sections[0]
    sec.page_width=Inches(210/25.4);sec.page_height=Inches(297/25.4)
    sec.top_margin=Inches(.45); sec.bottom_margin=Inches(.45); sec.left_margin=Inches(.55); sec.right_margin=Inches(.55)
    styles=doc.styles
    styles['Normal'].font.name='Aptos'; styles['Normal'].font.size=Pt(9.5)
    styles['Title'].font.name='Aptos Display'; styles['Title'].font.size=Pt(20); styles['Title'].font.bold=True

    def linked_text(paragraph,value):
        for kind,part in _export_segments(value):
            if kind=='text':paragraph.add_run(part)
            else:
                link=OxmlElement('w:hyperlink');link.set(qn('r:id'),doc.part.relate_to(part,'http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink',is_external=True))
                run=OxmlElement('w:r');props=OxmlElement('w:rPr');color=OxmlElement('w:color');color.set(qn('w:val'),'17634F');props.append(color);run.append(props);node=OxmlElement('w:t');node.text='Consulter la source';run.append(node);link.append(run);paragraph._p.append(link)
        return paragraph

    def shade(cell,fill):
        tcPr=cell._tc.get_or_add_tcPr(); shd=OxmlElement('w:shd'); shd.set(qn('w:fill'),fill); tcPr.append(shd)
    def margins(cell,top=70,start=90,bottom=70,end=90):
        tc=cell._tc.get_or_add_tcPr(); mar=tc.first_child_found_in('w:tcMar')
        if mar is None: mar=OxmlElement('w:tcMar'); tc.append(mar)
        for tag,val in [('top',top),('start',start),('bottom',bottom),('end',end)]:
            el=OxmlElement('w:'+tag); el.set(qn('w:w'),str(val)); el.set(qn('w:type'),'dxa'); mar.append(el)
    def keep_table(table):
        for row in table.rows:
            trPr=row._tr.get_or_add_trPr(); el=OxmlElement('w:cantSplit'); trPr.append(el)
        if len(table.rows)<=12:
            for row in table.rows[:-1]:
                for cell in row.cells:
                    for paragraph in cell.paragraphs:paragraph.paragraph_format.keep_with_next=True
    def label_value_table(rows,widths=(2.15,4.75)):
        table=doc.add_table(rows=0,cols=2); table.alignment=WD_TABLE_ALIGNMENT.CENTER; table.style='Table Grid'
        for k,v in rows:
            if not v: continue
            cells=table.add_row().cells; cells[0].text=str(k); cells[1].text='';linked_text(cells[1].paragraphs[0],v)
            cells[0].width=Inches(widths[0]); cells[1].width=Inches(widths[1])
            cells[0].vertical_alignment=cells[1].vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            shade(cells[0],'EAF3F1')
            for c in cells: margins(c)
            for r in cells[0].paragraphs[0].runs: r.bold=True; r.font.size=Pt(9)
            for r in cells[1].paragraphs[0].runs: r.font.size=Pt(9)
        keep_table(table); return table
    property_color=_dossier_color(p)
    def heading(text):
        para=doc.add_paragraph(); para.paragraph_format.space_before=Pt(7); para.paragraph_format.space_after=Pt(3); para.paragraph_format.keep_with_next=True
        r=para.add_run(text); r.bold=True; r.font.size=Pt(11); r.font.color.rgb=RGBColor.from_string(property_color)
        return para

    for _,raw,w,hp in _brand_photo(p,'logo'):
        para=doc.add_paragraph();para.alignment=WD_ALIGN_PARAGRAPH.CENTER
        scale=min(2.15/w,.8/hp);para.add_run().add_picture(io.BytesIO(raw),width=Inches(w*scale),height=Inches(hp*scale))
    title=doc.add_paragraph(); title.alignment=WD_ALIGN_PARAGRAPH.CENTER; title.paragraph_format.space_after=Pt(4)
    r=title.add_run('DOSSIER D’ESTIMATION IMMOBILIÈRE'); r.bold=True; r.font.size=Pt(18); r.font.color.rgb=RGBColor(0x17,0x21,0x2B)
    sub=doc.add_paragraph(); sub.alignment=WD_ALIGN_PARAGRAPH.CENTER; sub.paragraph_format.space_after=Pt(7)
    rr=sub.add_run('ESTIM’IA — visite et estimation'); rr.italic=True; rr.font.size=Pt(9); rr.font.color.rgb=RGBColor(0x66,0x66,0x66)
    datep=doc.add_paragraph(); datep.alignment=WD_ALIGN_PARAGRAPH.CENTER; datep.paragraph_format.space_after=Pt(7)
    dr=datep.add_run('Document généré le '+(p.generated_date or datetime.now().strftime('%d/%m/%Y'))); dr.font.size=Pt(8.5); dr.font.color.rgb=RGBColor(0x66,0x66,0x66)

    cover=doc.add_paragraph();cover.alignment=WD_ALIGN_PARAGRAPH.CENTER
    run=cover.add_run(' — '.join(str(x) for x in [p.property_type,p.surface+' m²' if p.surface else ''] if x));run.bold=True;run.font.size=Pt(14)
    for line in _cover_address_lines(p):
        if line:
            para=doc.add_paragraph(line);para.alignment=WD_ALIGN_PARAGRAPH.CENTER
    valid_photos=_dossier_photos(p.photos)
    if valid_photos:
        name,raw,w,h=valid_photos[0];scale=min(6.2/w,3.7/h)
        para=doc.add_paragraph();para.alignment=WD_ALIGN_PARAGRAPH.CENTER
        para.add_run().add_picture(io.BytesIO(raw),width=Inches(w*scale),height=Inches(h*scale))
        para=doc.add_paragraph(name);para.alignment=WD_ALIGN_PARAGRAPH.CENTER
    for _,raw,w,hp in _brand_photo(p,'advisor_photo'):
        para=doc.add_paragraph();para.alignment=WD_ALIGN_PARAGRAPH.CENTER
        scale=min(.7/w,.8/hp);para.add_run().add_picture(io.BytesIO(raw),width=Inches(w*scale),height=Inches(hp*scale))
    for line in _dossier_advisor(p):
        para=doc.add_paragraph(line);para.alignment=WD_ALIGN_PARAGRAPH.CENTER
    doc.add_page_break()
    heading('SYNTHÈSE DU BIEN')
    heading('DOSSIER')
    meta=[('Propriétaire(s)',_dossier_owner_names(p)),('Téléphone',p.phone),('Adresse',p.address),('Commune',p.commune),
          ('Cadastre',(' • '.join([str(x.get('section','')).upper()+' '+str(int(re.sub(r'\\D','',str(x.get('numero',''))) or '0')) for x in p.parcels if x.get('section') and x.get('numero')]) if p.parcels else (('Section '+p.section.upper()+' — Parcelle '+str(int(re.sub(r'\\D','',p.parcel) or '0'))) if p.section and p.parcel else ''))),
          ('Type',p.property_type),('Surface habitable',(p.surface+' m²') if p.surface else ''),('Surface Carrez',(p.surface_carrez+' m²') if p.surface_carrez else '')]
    label_value_table(meta)

    refs=[x for x in p.parcels if isinstance(x,dict) and x.get('section') and x.get('numero')]
    if not refs and p.section and p.parcel: refs=[{"section":p.section,"numero":p.parcel}]
    if p.commune and refs:
        try:
            if len(refs)>1:
                img,_,_=_multi_context_map_png(p.commune,refs,760,500)
            else:
                img,_,_,_,_=_context_map_png(p.commune,refs[0]["section"],refs[0]["numero"],760,500)
            heading('PLAN CADASTRAL')
            doc.add_picture(img,width=Inches(5.35)); doc.paragraphs[-1].alignment=WD_ALIGN_PARAGRAPH.CENTER
            refs_txt=' • '.join(str(x["section"]).upper()+' '+str(int(re.sub(r"\\D","",str(x["numero"])) or "0")) for x in refs)
            cap=doc.add_paragraph(f'{p.commune} — Parcelles : {refs_txt}')
            cap.alignment=WD_ALIGN_PARAGRAPH.CENTER; cap.paragraph_format.space_after=Pt(4)
            for r in cap.runs: r.font.size=Pt(8); r.font.italic=True
        except Exception as e:
            note=doc.add_paragraph('Plan cadastral temporairement indisponible lors de la génération du document.')
            note.alignment=WD_ALIGN_PARAGRAPH.CENTER
            for r in note.runs: r.font.size=Pt(8); r.font.italic=True

    if p.sections:
        heading('RELEVÉ DE VISITE')
        for secdata in p.sections:
            title=str(secdata.get('title','')).strip()
            rows=secdata.get('rows') or []
            rows=[[str(x[0]),str(x[1])] for x in rows if isinstance(x,(list,tuple)) and len(x)>=2 and str(x[1]).strip()]
            if not rows: continue
            heading(title)
            label_value_table(rows)
    elif p.facts.strip():
        heading('RELEVÉ DE VISITE')
        for line in [x.strip() for x in p.facts.splitlines() if x.strip()]:
            doc.add_paragraph(line)


    # Photographies ajoutées au dossier. Les contrôles de l'interface ne sont jamais exportés.
    if p.photos:
        import base64
        heading('PHOTOGRAPHIES DU BIEN')
        valid=[(name,raw) for name,raw,w,h in valid_photos]
        for i in range(0,len(valid),2):
            table=doc.add_table(rows=1,cols=2); table.alignment=WD_TABLE_ALIGNMENT.CENTER
            for j in range(2):
                cell=table.rows[0].cells[j]
                if i+j>=len(valid): continue
                name,raw=valid[i+j]
                try:
                    bio=io.BytesIO(raw)
                    pcell=cell.paragraphs[0]; pcell.alignment=WD_ALIGN_PARAGRAPH.CENTER
                    from PIL import Image
                    with Image.open(bio) as image: w,h=image.size
                    bio.seek(0); scale=min(3.0/w,2.25/h)
                    run=pcell.add_run(); run.add_picture(bio,width=Inches(w*scale),height=Inches(h*scale))
                    pcell.paragraph_format.space_after=Pt(4)
                    cap=cell.add_paragraph(str(name)); cap.alignment=WD_ALIGN_PARAGRAPH.CENTER
                    cap.paragraph_format.space_before=Pt(2); cap.paragraph_format.space_after=Pt(4)
                    for rr in cap.runs: rr.font.size=Pt(7); rr.font.italic=True
                except Exception:
                    pass

            keep_table(table)

    if p.estimation.get('comparables'):
        heading('VENTES RÉALISÉES — RÉFÉRENCES DVF')
        doc.add_paragraph('Transactions utilisées dans le calcul statistique ; leur comparabilité qualitative doit être appréciée lors de la visite.')
        table=doc.add_table(rows=1,cols=4);table.style='Table Grid'
        header=OxmlElement('w:tblHeader');table.rows[0]._tr.get_or_add_trPr().append(header)
        for cell,value in zip(table.rows[0].cells,['Date','Surface','Prix de vente','Prix / m²']):cell.text=value
        for values in p.estimation['comparables'][:30]:
            if isinstance(values,list) and len(values)==4:
                for cell,value in zip(table.add_row().cells,values):cell.text=str(value)
        if p.estimation.get('source'):linked_text(doc.add_paragraph('Source : '),p.estimation['source'])
    for group_title,group_items in [('ANNONCES SIMILAIRES ROQUES IMMOBILIER',p.roques_annonces[:4]),('AUTRES ANNONCES SIMILAIRES',p.annonces)]:
        if not group_items:continue
        heading(group_title)
        doc.add_paragraph('Biens proposés à la vente classés par secteur, type et surface, indépendamment du prix estimé. Chaque carte précise son inclusion ou non dans le repère annonces. État, étage, prestations et disponibilité à confirmer auprès des agences.').paragraph_format.keep_with_next=True
        pictures=_export_market_images(group_items)
        for index,item in enumerate(group_items[:6]):
            heading(str(index+1)+'  '+str(item.get('titre','Bien proposé à la vente')))
            if pictures[index]:
                para=doc.add_paragraph();para.alignment=WD_ALIGN_PARAGRAPH.CENTER
                from PIL import Image as PILImage
                with PILImage.open(io.BytesIO(pictures[index])) as card_image: iw,ih=card_image.size
                scale=min(3.1/iw,2.5/ih)
                para.add_run().add_picture(io.BytesIO(pictures[index]),width=Inches(iw*scale),height=Inches(ih*scale))
                para.paragraph_format.keep_with_next=True
            else:doc.add_paragraph('Photo de cette annonce indisponible lors de l’export.').paragraph_format.keep_with_next=True
            card_table=label_value_table([('Prix affiché',item.get('prix')),('Agence',item.get('site'))])
            for row in card_table.rows:
                for cell in row.cells:
                    for para in cell.paragraphs:para.paragraph_format.keep_with_next=True
            if item.get('description'):doc.add_paragraph(str(item['description'])).paragraph_format.keep_with_next=True
            url=str(item.get('url',''))
            if urllib.parse.urlsplit(url).scheme in ('http','https'):
                para=doc.add_paragraph('Source : ')
                link=OxmlElement('w:hyperlink');link.set(qn('r:id'),doc.part.relate_to(url,'http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink',is_external=True))
                run=OxmlElement('w:r');text=OxmlElement('w:t');text.text='Consulter l’annonce';run.append(text);link.append(run);para._p.append(link)

    conclusion_heading=heading('CONCLUSION ET AVIS DE VALEUR')
    conclusion_heading.paragraph_format.page_break_before=False
    if p.estimation.get('centrale'):
        heading('ESTIMATION DU BIEN')
        estimate_table=label_value_table([('Valeur centrale',p.estimation.get('centrale')),('Fourchette basse',p.estimation.get('basse')),('Fourchette haute',p.estimation.get('haute'))])
        for run in estimate_table.rows[0].cells[1].paragraphs[0].runs:
            run.font.size=Pt(14); run.bold=True; run.font.color.rgb=RGBColor.from_string(property_color)
        for row in estimate_table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs: paragraph.paragraph_format.keep_with_next=True
        doc.add_paragraph(str(p.estimation.get('texte') or 'Valeur statistique indicative issue des ventes DVF, sans ajustement qualitatif.')).paragraph_format.keep_together=True
    else:
        heading('ESTIMATION DU BIEN')
        doc.add_paragraph('Estimation non calculée dans ce dossier.')
    if p.estimation.get('reperes'):
        heading('REPÈRES AU MÈTRE CARRÉ ET AJUSTEMENT')
        label_value_table(p.estimation['reperes'])
    if p.estimation.get('retenue'):
        heading('ESTIMATION RETENUE ET VALIDÉE')
        label_value_table([('Montant retenu',p.estimation.get('retenue')),('Justification',p.estimation.get('justification'))])
    for label,key in [('Points forts','forts'),('Points de vigilance','limites'),('Travaux à envisager','travaux'),('Choix des comparables','comparables')]:
        if str(p.argumentaire.get(key,'')).strip():
            heading(label);doc.add_paragraph(str(p.argumentaire[key]))
    doc.add_paragraph('Les prix demandés des annonces ne sont pas des prix de vente. Les caractéristiques non vérifiées et les diagnostics non communiqués restent à confirmer. Les corrections d’état et les budgets de travaux retenus sont détaillés dans le calcul. Leur pertinence reste à vérifier par comparaison et sur devis ; aucun DPE ni montant de travaux non déclaré n’est présumé.')

    doc.add_paragraph('Avis de valeur indicatif établi à partir des informations disponibles ; ne constitue ni une expertise immobilière ni un mesurage certifié.')
    if p.estimation.get('calcul'):
        heading('DÉCOMPOSITION DE LA VALEUR');label_value_table(p.estimation['calcul'])
    if p.client_conclusion.strip():
        heading('AVIS AU PROPRIÉTAIRE')
        client_paragraphs=p.client_conclusion.split('\n\n')
        for i,paragraph in enumerate(client_paragraphs):
            para=doc.add_paragraph(paragraph);para.paragraph_format.keep_with_next=(i==len(client_paragraphs)-2);para.alignment=WD_ALIGN_PARAGRAPH.LEFT if '\n' in paragraph else WD_ALIGN_PARAGRAPH.JUSTIFY

    # footer + page number field
    footer=sec.footer.paragraphs[0]; footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
    fr=footer.add_run(_dossier_advisor(p)[1]+f' • ESTIM’IA {APP_VERSION} / méthode 1.0 • Page '); fr.font.size=Pt(8); fr.font.color.rgb=RGBColor(0x77,0x77,0x77)
    fld=OxmlElement('w:fldSimple'); fld.set(qn('w:instr'),'PAGE'); footer._p.append(fld)
    footer.add_run(' / ');total=OxmlElement('w:fldSimple');total.set(qn('w:instr'),'NUMPAGES');footer._p.append(total)

    out=io.BytesIO(); doc.save(out); out.seek(0)
    safe=re.sub(r'[^A-Za-z0-9_-]+','_',p.owner or p.address or 'bien').strip('_') or 'bien'
    return StreamingResponse(out,media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',headers={'Content-Disposition':f'attachment; filename="Dossier_estimation_{safe}.docx"'})


@app.post("/api/pdf")
def pdf_export(p:WordPayload):
    p=_clean_export_payload(p)
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage, KeepTogether, PageBreak, CondPageBreak
    import base64
    theme=colors.HexColor('#'+_dossier_color(p))
    out=io.BytesIO(); doc=SimpleDocTemplate(out,pagesize=A4,rightMargin=14*mm,leftMargin=14*mm,topMargin=13*mm,bottomMargin=14*mm)
    styles=getSampleStyleSheet()
    title=ParagraphStyle('TitleX',parent=styles['Title'],fontName='Helvetica-Bold',fontSize=17,leading=20,textColor=theme,alignment=TA_CENTER,spaceAfter=3*mm)
    date_style=ParagraphStyle('DateX',parent=styles['Normal'],fontSize=8,textColor=colors.HexColor('#666666'),alignment=TA_CENTER,spaceAfter=4*mm)
    h=ParagraphStyle('HX',parent=styles['Heading2'],fontName='Helvetica-Bold',fontSize=10.5,leading=13,textColor=theme,spaceBefore=4*mm,spaceAfter=2*mm,keepWithNext=True)
    normal=ParagraphStyle('NX',parent=styles['Normal'],fontSize=8.5,leading=11)
    market_intro=ParagraphStyle('MarketIntro',parent=normal,keepWithNext=True)
    cap=ParagraphStyle('CapX',parent=normal,fontSize=7.5,textColor=colors.HexColor('#555555'),alignment=TA_CENTER)
    from xml.sax.saxutils import escape
    def text(value):return ''.join(escape(part) if kind=='text' else '<link href="'+escape(part,{'\"':'&quot;'})+'" color="#17634F">Consulter la source</link>' for kind,part in _export_segments(value))
    story=[Paragraph('DOSSIER D’ESTIMATION IMMOBILIÈRE',title),Paragraph('ESTIM’IA - visite et estimation',date_style),Paragraph('Document généré le '+(p.generated_date or datetime.now().strftime('%d/%m/%Y')),date_style)]
    for _,raw,w,hp in _brand_photo(p,'logo'):
        story.insert(0,RLImage(io.BytesIO(raw),width=55*mm,height=21*mm,kind='proportional'))
    estimate_value=ParagraphStyle('EstimateValue',parent=normal,fontName='Helvetica-Bold',fontSize=14,leading=18,textColor=theme)
    def add_table(rows,highlight_estimate=False):
        data=[]
        for k,v in rows:
            if str(v).strip(): data.append([Paragraph(text(k),normal),Paragraph(text(v),estimate_value if highlight_estimate and k=='Valeur centrale' else normal)])
        if not data:return
        t=Table(data,colWidths=[52*mm,112*mm],repeatRows=0,hAlign='CENTER')
        t.setStyle(TableStyle([('GRID',(0,0),(-1,-1),.4,colors.HexColor('#CCD5DB')),('BACKGROUND',(0,0),(0,-1),colors.HexColor('#F2F6F5')),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4),('TEXTCOLOR',(0,0),(0,-1),theme)]));story.append(t)
    story.append(Spacer(1,10*mm))
    story.append(Paragraph(text(' — '.join(x for x in [p.property_type,p.surface+' m²' if p.surface else ''] if x)),title))
    for line in _cover_address_lines(p):
        if line:story.append(Paragraph(text(line),date_style))
    valid_photos=_dossier_photos(p.photos)
    if valid_photos:
        name,raw,w,hp=valid_photos[0]
        story.extend([RLImage(io.BytesIO(raw),width=164*mm,height=95*mm,kind='proportional'),Paragraph(text(name),cap),Spacer(1,8*mm)])
    for _,raw,w,hp in _brand_photo(p,'advisor_photo'):
        story.extend([RLImage(io.BytesIO(raw),width=18*mm,height=21*mm,kind='proportional'),Spacer(1,2*mm)])
    for line in _dossier_advisor(p):story.append(Paragraph(text(line),date_style))
    story.extend([PageBreak(),Paragraph('SYNTHÈSE DU BIEN',h)])
    story.append(Paragraph('DOSSIER',h))
    refs=[x for x in p.parcels if isinstance(x,dict) and x.get('section') and x.get('numero')]
    cad=' • '.join(str(x.get('section','')).upper()+' '+re.sub(r'\D','',str(x.get('numero',''))) for x in refs)
    add_table([('Propriétaire(s)',_dossier_owner_names(p)),('Téléphone',p.phone),('Adresse',p.address),('Commune',p.commune),('Cadastre',cad),('Type',p.property_type),('Surface habitable',(p.surface+' m²') if p.surface else ''),('Surface Carrez',(p.surface_carrez+' m²') if p.surface_carrez else '')])
    if p.commune and refs:
        story.append(Paragraph('PLAN CADASTRAL',h))
        try:
            img,_,_=_multi_context_map_png(p.commune,refs,760,500) if len(refs)>1 else (lambda x:(x[0],x[1],x[2]))(_context_map_png(p.commune,refs[0]['section'],refs[0]['numero'],760,500))
            story.append(RLImage(img,width=164*mm,height=108*mm));story.append(Paragraph((p.commune+' - Parcelles : '+cad),cap))
        except Exception: story.append(Paragraph('Plan cadastral temporairement indisponible lors de la generation du document.',cap))
    if p.sections:
        story.append(Paragraph('RELEVÉ DE VISITE',h))
        for s in p.sections:
            rows=s.get('rows') or []
            rows=[(x[0],x[1]) for x in rows if isinstance(x,(list,tuple)) and len(x)>=2 and str(x[1]).strip()]
            if rows:
                story.append(Paragraph(text(re.sub('[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]', '', str(s.get('title') or 'Informations')).strip()),h));add_table(rows)
    elif p.facts.strip():
        story.extend([Paragraph('RELEVÉ DE VISITE',h),Paragraph(text(p.facts).replace('\n','<br/>'),normal)])
    if p.photos:
        story.append(Paragraph('PHOTOGRAPHIES DU BIEN',h)); cells=[]
        for name,raw,w,hp in valid_photos:
            im=RLImage(io.BytesIO(raw),width=76*mm,height=52*mm,kind='proportional')
            cells.append([im,Paragraph(text(name),cap)])
        for i in range(0,len(cells),2):
            row=cells[i:i+2]
            while len(row)<2: row.append(['',''])
            t=Table([[row[0][0],row[1][0]],[row[0][1],row[1][1]]],colWidths=[82*mm,82*mm],hAlign='CENTER')
            t.setStyle(TableStyle([('BOX',(0,0),(-1,-1),.35,colors.HexColor('#CCD5DB')),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('ALIGN',(0,0),(-1,-1),'CENTER'),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4)]));
            if i==0:story[-1:]=[KeepTogether([story[-1],t,Spacer(1,2*mm)])]
            else:story.extend([KeepTogether([t]),Spacer(1,2*mm)])
    if p.estimation.get('comparables'):
        dvf_start=len(story)
        story.extend([Paragraph('VENTES RÉALISÉES — RÉFÉRENCES DVF',h),Paragraph('Transactions utilisées dans le calcul statistique ; leur comparabilité qualitative doit être appréciée lors de la visite.',market_intro)])
        rows=[['Date','Surface','Prix de vente','Prix / m²']]+[r for r in p.estimation['comparables'][:30] if isinstance(r,list) and len(r)==4]
        table=Table([[Paragraph(text(v),normal) for v in row] for row in rows],colWidths=[35*mm,35*mm,47*mm,47*mm],repeatRows=1)
        table.setStyle(TableStyle([('GRID',(0,0),(-1,-1),.4,colors.HexColor('#CCD5DB')),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#F2F6F5')),('VALIGN',(0,0),(-1,-1),'TOP')]))
        block=[table]
        if p.estimation.get('source'):block.append(Paragraph('Source : '+text(p.estimation['source']),normal))
        story[dvf_start:]=[KeepTogether(story[dvf_start:]+block)]
    for group_title,group_items in [('ANNONCES SIMILAIRES ROQUES IMMOBILIER',p.roques_annonces[:4]),('AUTRES ANNONCES SIMILAIRES',p.annonces)]:
        if not group_items:continue
        group_start=len(story)
        story.append(Paragraph(group_title,h))
        story.append(Paragraph('Biens proposés à la vente classés par secteur, type et surface, indépendamment du prix estimé. Chaque carte précise son inclusion ou non dans le repère annonces. État, étage, prestations et disponibilité à confirmer auprès des agences.',market_intro))
        pictures=_export_market_images(group_items)
        for index,item in enumerate(group_items[:6]):
            card=[Paragraph(text(str(index+1)+'  '+str(item.get('titre','Bien proposé à la vente'))),h)]
            if pictures[index]:card.append(RLImage(io.BytesIO(pictures[index]),width=105*mm,height=65*mm,kind='proportional'))
            else:card.append(Paragraph('Photo de cette annonce indisponible lors de l’export.',cap))
            card.extend([Paragraph('<b>Prix affiché : '+text(item.get('prix'))+'</b>',normal),Paragraph(text(item.get('site')),normal),Paragraph(text(item.get('description')),normal)])
            url=str(item.get('url',''))
            if urllib.parse.urlsplit(url).scheme in ('http','https'):card.append(Paragraph('<link href="'+escape(url,{'"':'&quot;'})+'" color="#0d705a">Consulter l’annonce</link>',normal))
            card.append(Spacer(1,3*mm))
            if index==0:story[group_start:]=[KeepTogether(story[group_start:]+card)]
            else:story.append(KeepTogether(card))
    conclusion_start=len(story)
    story.append(Paragraph('CONCLUSION ET AVIS DE VALEUR',h))
    story.append(Paragraph('ESTIMATION DU BIEN',h))
    if p.estimation.get('centrale'):
        block_start=conclusion_start
        add_table([('Valeur centrale',p.estimation.get('centrale')),('Fourchette basse',p.estimation.get('basse')),('Fourchette haute',p.estimation.get('haute'))],highlight_estimate=True)
        story[block_start:]=[KeepTogether(story[block_start:])]
        story.append(Paragraph(text(p.estimation.get('texte') or 'Valeur statistique indicative issue des ventes DVF, sans ajustement qualitatif.'),normal))
    else:story.append(Paragraph('Estimation non calculée dans ce dossier.',normal))
    if p.estimation.get('reperes'):
        story.append(Paragraph('REPÈRES AU MÈTRE CARRÉ ET AJUSTEMENT',h))
        add_table(p.estimation['reperes'])
    if p.estimation.get('retenue'):
        story.append(Paragraph('ESTIMATION RETENUE ET VALIDÉE',h))
        add_table([('Montant retenu',p.estimation.get('retenue')),('Justification',p.estimation.get('justification'))])
    for label,key in [('Points forts','forts'),('Points de vigilance','limites'),('Travaux à envisager','travaux'),('Choix des comparables','comparables')]:
        if str(p.argumentaire.get(key,'')).strip():story.extend([Paragraph(label,h),Paragraph(text(p.argumentaire[key]),normal)])
    story.append(Spacer(1,3*mm))
    story.append(Paragraph('Les prix demandés des annonces ne sont pas des prix de vente. Les caractéristiques non vérifiées et les diagnostics non communiqués restent à confirmer. Les corrections d’état et les budgets de travaux retenus sont détaillés dans le calcul. Leur pertinence reste à vérifier par comparaison et sur devis ; aucun DPE ni montant de travaux non déclaré n’est présumé.',normal))
    story.append(Paragraph('Avis de valeur indicatif établi à partir des informations disponibles ; ne constitue ni une expertise immobilière ni un mesurage certifié.',normal))
    if p.estimation.get('calcul'):
        story.append(Paragraph('DÉCOMPOSITION DE LA VALEUR',h));add_table(p.estimation['calcul'])
    if p.client_conclusion.strip():
        story.append(Paragraph('AVIS AU PROPRIÉTAIRE',h))
        client_style=ParagraphStyle('ClientConclusion',parent=normal,alignment=TA_JUSTIFY,spaceAfter=2*mm)
        client_blocks=[Paragraph(text(paragraph).replace('\n','<br/>'),client_style) for paragraph in p.client_conclusion.split('\n\n') if paragraph.strip()]
        story.extend(client_blocks[:-2])
        story.append(KeepTogether(client_blocks[-2:]))
    # Individual paragraphs and table rows paginate naturally; headings stay with the next block.
    def footer(canvas,docx):
        canvas.saveState();canvas.setFont('Helvetica',7);canvas.setFillColor(colors.HexColor('#777777'));canvas.drawCentredString(A4[0]/2,7*mm,f'{_dossier_advisor(p)[1]} - ESTIM’IA {APP_VERSION} / méthode 1.0 - Page {docx.page}');canvas.restoreState()
    doc.build(story,onFirstPage=footer,onLaterPages=footer);out.seek(0)
    safe=re.sub(r'[^A-Za-z0-9_-]+','_',p.owner or p.address or 'bien').strip('_') or 'bien'
    return StreamingResponse(out,media_type='application/pdf',headers={'Content-Disposition':f'attachment; filename="Dossier_estimation_{safe}.pdf"'})

@app.post("/api/transcribe")
async def transcribe(audio: UploadFile=File(...)):
    raise HTTPException(410,"Transcription serveur désactivée : utilisez la dictée du navigateur.")
    content=await audio.read()
    if not content: raise HTTPException(400,"Enregistrement audio vide.")
    ctype=audio.content_type or "audio/webm"
    try:
        result=multipart_request(
            "https://api.openai.com/v1/audio/transcriptions",
            {"model":"gpt-transcribe","language":"fr"},
            [("file",audio.filename or "visite.webm",content,ctype)],
            {"Authorization":f"Bearer {api_key()}"}
        )
        return {"text":result.get("text","")}
    except urllib.error.HTTPError as e:
        detail=e.read().decode(errors="ignore")
        raise HTTPException(e.code,detail[:800])
    except Exception as e: raise HTTPException(500,str(e))

class StructReq(BaseModel):
    notes:str
    address:str=""
    type:str=""
    surface:str=""

@app.post("/api/structure")
def structure(req:StructReq):
    raise HTTPException(410,"Structuration serveur désactivée : analyse locale dans le navigateur.")
    prompt=f"""Tu es ESTIM'IA, assistant d'un agent immobilier français.
Transforme les notes de visite en JSON factuel. N'invente rien.
Conserve les incertitudes avec la mention "à confirmer".
Adresse: {req.address}
Type déclaré: {req.type}
Surface déclarée: {req.surface}
Notes:
{req.notes}

Retourne UNIQUEMENT un objet JSON avec, quand disponible:
type_retenu, surface_m2, pieces, chambres, surfaces_chambres, etage_niveau,
exposition, terrasse_balcon, parking_garage, cave_annexes, etat_general,
travaux_rafraichissement, chauffage, climatisation, menuiseries, volets,
dpe, diagnostics, acces, vue, cuisine, salle_eau_sdb, wc, points_valorisants,
points_a_pondérer, questions_a_confirmer."""
    payload=json.dumps({
        "model":"gpt-5.6-luna",
        "input":prompt,
        "text":{"format":{"type":"json_object"}}
    }).encode()
    request=urllib.request.Request("https://api.openai.com/v1/responses",data=payload,headers={
        "Authorization":f"Bearer {api_key()}","Content-Type":"application/json"
    },method="POST")
    try:
        with urllib.request.urlopen(request,timeout=120) as r: data=json.loads(r.read())
        text=""
        for item in data.get("output",[]):
            for c in item.get("content",[]):
                if c.get("type")=="output_text": text+=c.get("text","")
        return json.loads(text)
    except urllib.error.HTTPError as e:
        raise HTTPException(e.code,e.read().decode(errors="ignore")[:800])
    except Exception as e: raise HTTPException(500,str(e))

@app.post("/api/save")
async def save(address:str=Form(""),type:str=Form(""),surface:str=Form(""),notes:str=Form(""),correction:str=Form(""),
               owner:str=Form(""),owner_phone:str=Form(""),cad_commune:str=Form(""),cad_section:str=Form(""),cad_parcel:str=Form(""),
               photos:list[UploadFile]=File(default=[])):
    raise HTTPException(410,"Sauvegarde serveur désactivée. Les dossiers sont enregistrés sur votre appareil. Les anciens fichiers ne sont pas supprimés automatiquement.")
    did="EST-"+uuid.uuid4().hex[:8].upper()
    folder=DATA/did; folder.mkdir()
    meta={"id":did,"owner":owner,"owner_phone":owner_phone,"address":address,"type":type,"surface":surface,
          "cadastre":{"commune":cad_commune,"section":cad_section,"parcel":cad_parcel},
          "notes":notes,"correction":correction}
    saved=0
    for i,p in enumerate(photos[:60],1):
        raw=await p.read()
        ext=Path(p.filename or "").suffix.lower() or ".jpg"
        (folder/f"{i:02d}{ext}").write_bytes(raw); saved+=1
    (folder/"dossier.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf-8")
    return {"id":did,"photos":saved}


# V13.50 : index DVF local provenant des archives officielles DGFiP.
# Cache de production distinct : l'ancien cache contenait des fixtures de test.
_DVF_DB=DATA/'dvf_officiel.sqlite3'
_DVF_LOCK=threading.Lock()
_DVF_IMPORT_LIMIT=110*1024*1024

def _dvf_db():
    db=sqlite3.connect(str(_DVF_DB),timeout=30)
    db.execute('CREATE TABLE IF NOT EXISTS ventes (annee INTEGER, mutation TEXT, code TEXT, date TEXT, prix REAL, surface REAL, type TEXT, adresse TEXT, PRIMARY KEY(annee,mutation,code))')
    db.execute('CREATE INDEX IF NOT EXISTS idx_ventes_code_type ON ventes(code,type)')
    db.commit();return db

def _dvf_decimal(v):
    try:return float(str(v or '').strip().replace(' ', '').replace(',', '.'))
    except (ValueError,TypeError):return 0.0

def _dvf_ingest_stream(stream, year, target_code, db):
    # DGFiP: chaque ligne correspond à un local ou à une parcelle. Le prix est celui
    # de la mutation entière. Éviter impérativement de sommer les prix répétés.
    import collections
    sample=stream.readline().decode('utf-8-sig',errors='replace')
    delim='|' if sample.count('|')>sample.count(';') else ';'
    import itertools
    rows=csv.DictReader(itertools.chain([sample],(line.decode('utf-8-sig',errors='replace') for line in stream)),delimiter=delim)
    if not rows.fieldnames or not {'Code commune','Valeur fonciere','Type local','Surface reelle bati'}.issubset(set(rows.fieldnames)):
        raise ValueError('Colonnes du fichier DGFiP non reconnues')
    groups=collections.defaultdict(lambda:{'locals':{},'prix':0,'date':'','adresse':''})
    matched=0
    for r in rows:
        code=str(r.get('Code commune') or '').zfill(3)
        dep=str(r.get('Code departement') or '').strip()
        insee=dep.zfill(2)+code if len(dep)<=2 else dep+code
        if insee!=target_code:continue
        matched+=1
        if str(r.get('Nature mutation') or '').lower().strip()!='vente':continue
        mutation=(r.get('No disposition') or '000001').strip()+'-'+(r.get('Id mutation') or '').strip()
        if not mutation.strip('-'):continue
        g=groups[mutation];g['prix']=_dvf_decimal(r.get('Valeur fonciere'));g['date']=r.get('Date mutation') or ''
        g['adresse']=str(r.get('Adresse voie') or '')[:140]
        typ=str(r.get('Type local') or '').strip();surf=_dvf_decimal(r.get('Surface reelle bati'))
        if typ in ('Maison','Appartement') and surf>0:
            # Plusieurs parcelles peuvent répéter le même local; cette clé minimise
            # les doublons mais ne permet pas de distinguer des locaux identiques.
            # En cas d'ambiguïté, rejeter la mutation plutôt que surévaluer.
            key=(str(r.get('Identifiant local') or ''),typ,surf,str(r.get('Nombre pieces principales') or ''))
            if not key[0]:key=(typ,surf,str(r.get('Nombre pieces principales') or ''))
            g['locals'][key]=(typ,surf)
    inserted=0
    for mutation,g in groups.items():
        locals_=list(g['locals'].values())
        if len(locals_)!=1 or g['prix']<=10000:continue
        typ,surf=locals_[0]
        if not 15<=surf<=1000:continue
        db.execute('INSERT OR REPLACE INTO ventes VALUES (?,?,?,?,?,?,?,?)',(year,mutation,target_code,g['date'],g['prix'],surf,typ,g['adresse']))
        inserted+=1
    return matched,inserted

@app.post('/api/estimation/dvf/import')
async def dvf_import(file: UploadFile=File(...), commune: str=Form(...)):
    # Import manuel de l'archive annuelle DGFiP. Les données ne quittent pas Render.
    code=commune.strip()
    if not re.fullmatch(r'\d{5}',code):
        r=_resolve_commune(code)
        if not r:raise HTTPException(400,'Commune non reconnue')
        code=str(r['code'])
    if not re.fullmatch(r'\d{5}',code):raise HTTPException(400,'Code INSEE invalide')
    if not (file.filename or '').lower().endswith('.zip'):raise HTTPException(400,'Archive ZIP DGFiP requise')
    size=0
    with tempfile.NamedTemporaryFile(suffix='.zip',delete=False) as f:
        path=f.name
        try:
            while True:
                chunk=await file.read(1024*1024)
                if not chunk:break
                size+=len(chunk)
                if size>_DVF_IMPORT_LIMIT:raise HTTPException(413,'Archive supérieure à 110 Mo : importer une archive annuelle moins volumineuse ou préparer un fichier communal')
                f.write(chunk)
        except BaseException:
            os.unlink(path);raise
    try:
        with _DVF_LOCK:
            db=_dvf_db()
            try:
                with zipfile.ZipFile(path) as z:
                    members=[x for x in z.infolist() if not x.is_dir() and x.filename.lower().endswith(('.txt','.csv'))]
                    if not members:raise HTTPException(400,'Aucun fichier DVF TXT ou CSV dans le ZIP')
                    total=0;matched=0
                    for m in members:
                        if m.file_size>700*1024*1024:raise HTTPException(413,'Fichier décompressé trop volumineux')
                        yr=re.search(r'20(?:2[0-9]|1[0-9])',m.filename)
                        if not yr:yr=re.search(r'20(?:2[0-9]|1[0-9])',file.filename)
                        if not yr:raise HTTPException(400,'Année absente du nom du fichier : renommer ZIP avec année (ex. 2025)')
                        with z.open(m) as st:
                            n,k=_dvf_ingest_stream(st,int(yr.group()),code,db)
                            matched+=n;total+=k
                    db.commit()
                return {'status':'importe','code_insee':code,'lignes_commune':matched,'ventes_importees':total,'message':f'{total} mutations simples importées pour {code}. Relancer la recherche DVF.'}
            finally:db.close()
    except zipfile.BadZipFile:raise HTTPException(400,'Archive ZIP illisible')
    except ValueError as e:raise HTTPException(400,str(e))
    finally:os.unlink(path)

def _dvf_local(code,typ,surface):
    if not _DVF_DB.exists():return [],0
    db=_dvf_db()
    try:
        rows=db.execute('SELECT annee,mutation,date,prix,surface,adresse FROM ventes WHERE code=? AND type=? ORDER BY date DESC',(code,'Maison' if typ=='111' else 'Appartement')).fetchall()
    finally:db.close()
    out=[]
    for year,mutation,date,prix,bati,adresse in rows:
        if not .55<=bati/surface<=1.8:continue
        out.append({'date':date,'prix':round(prix),'surface':bati,'prix_m2':round(prix/bati),'reference':f'{year}-{mutation}','adresse':adresse})
    return out,len(rows)

# V13.47 — Recherche DVF avec sources identifiées et diagnostics sans faux résultats.
# Source 1: Cerema DVF+ (si accessible); source 2: foncierdata.fr, données DGFiP
# (couverture partielle des communes). Aucun chiffre n'est inventé.
def _dvf_num(v):
    try:return float(str(v).replace(' ', '').replace('\\u202f','').replace(',','.'))
    except (ValueError,TypeError):return 0.0

def _dvf_rows(payload):
    if isinstance(payload,list):return payload
    if not isinstance(payload,dict):return []
    for key in ('results','resultats','data','features','mutations','transactions','items'):
        v=payload.get(key)
        if isinstance(v,list):return v
        if isinstance(v,dict):
            for sub in ('results','data','items','transactions'):
                if isinstance(v.get(sub),list):return v[sub]
    return []

def _dvf_pick(d,*keys):
    for key in keys:
        if key in d and d[key] is not None:return d[key]
    return None

def _dvf_extract(payload, typ, surface):
    raw=_dvf_rows(payload)
    seen=set(); comparables=[]
    for item in raw:
        d=item.get('properties',item) if isinstance(item,dict) else {}
        if not isinstance(d,dict):continue
        nb=_dvf_num(_dvf_pick(d,'nblocmut','nb_locaux','nombre_lots_batis','nombre_locaux'))
        if nb>1:continue
        kind=str(_dvf_pick(d,'codtypbien','type_local','type_bien','type') or '').lower()
        expected='maison' if typ=='111' else 'appartement'
        if kind and not (kind==typ or expected in kind or (typ=='111' and kind=='1') or (typ=='121' and kind=='2')):continue
        prix=_dvf_num(_dvf_pick(d,'valeurfonc','valeur_fonciere','valeur','prix','prix_vente'))
        bati=_dvf_num(_dvf_pick(d,'sbati','surface_reelle_bati','surface_bati','surface','surface_habitable'))
        date=str(_dvf_pick(d,'datemut','date_mutation','date','anneemut') or '')[:10]
        nature=str(_dvf_pick(d,'libnatmut','nature_mutation') or 'Vente').lower()
        if nature and 'vente' not in nature:continue
        if prix<=10000 or not 15<=bati<=1000 or not date:continue
        if not .55<=bati/surface<=1.8:continue
        key=str(_dvf_pick(d,'idnatmut','id_mutation','idmutation','reference') or '')
        unique=key or (date,str(prix),str(bati))
        if unique in seen:continue
        seen.add(unique)
        comparables.append({'date':date,'prix':round(prix),'surface':bati,'prix_m2':round(prix/bati),'reference':key})
    comparables.sort(key=lambda x:x['date'],reverse=True)
    return comparables,len(raw)


# V13.52 : source géolocalisée publique, téléchargée par département et année.
# La disponibilité dépend du service officiel ; le programme n'invente jamais de ventes.
def _dvf_geo_year(code, year, timeout=35):
    import gzip, io
    from urllib.request import Request, urlopen
    dept=code[:2] if not code.startswith(('97','98')) else code[:3]
    url=f'https://files.data.gouv.fr/geo-dvf/latest/csv/{year}/departements/{dept}.csv.gz'
    # Priorité au petit CSV communal : réduit drastiquement le temps et la mémoire Render.
    commune_url=f'https://files.data.gouv.fr/geo-dvf/latest/csv/{year}/communes/{dept}/{code}.csv'
    try:
        with urlopen(Request(commune_url,headers={'User-Agent':'ESTIMIA/13.52'}),timeout=15) as response:
            communal=response.read(8*1024*1024+1)
            if len(communal)>8*1024*1024:raise ValueError('CSV communal trop volumineux')
        data=communal
        url=commune_url
    except urllib.error.HTTPError as exc:
        if exc.code!=404:raise
        data=None
    if data is None:
        req=Request(url,headers={'User-Agent':'ESTIMIA/13.52 (DVF open data)','Accept':'application/gzip'})
        with urlopen(req,timeout=timeout) as response:
            compressed=response.read(90*1024*1024+1)
            if len(compressed)>90*1024*1024:raise ValueError('Archive départementale trop volumineuse')
        data=gzip.decompress(compressed)
        if len(data)>650*1024*1024:raise ValueError('Données décompressées trop volumineuses')
    text=io.StringIO(data.decode('utf-8-sig',errors='replace'))
    reader=csv.DictReader(text)
    if not {'id_mutation','code_commune','type_local','surface_reelle_bati','valeur_fonciere'}.issubset(reader.fieldnames or []):
        raise ValueError('Colonnes DVF géolocalisées non reconnues')
    import collections
    groups=collections.defaultdict(lambda:{'local_rows':[],'prix':0,'date':'','adresse':''})
    for r in reader:
        if str(r.get('code_commune') or '')!=code:continue
        if (r.get('nature_mutation') or '').lower().strip()!='vente':continue
        mutation=(r.get('id_mutation') or '')+'-'+(r.get('numero_disposition') or '')
        g=groups[mutation]
        g['prix']=_dvf_decimal(r.get('valeur_fonciere'))
        g['date']=r.get('date_mutation') or ''
        g['adresse']=str(r.get('adresse_nom_voie') or '')[:140]
        kind=(r.get('type_local') or '').strip()
        surf=_dvf_decimal(r.get('surface_reelle_bati'))
        if kind in ('Maison','Appartement') and surf>0:
            g['local_rows'].append((kind,surf,r.get('nombre_pieces_principales') or '',r.get('id_parcelle') or ''))
    count=0
    with _DVF_LOCK:
        db=_dvf_db()
        try:
            for mutation,g in groups.items():
                # Multiple distinct built premises are excluded; duplicated parcel rows
                # are collapsed only if identical (otherwise price allocation is unsafe).
                locals_=set(g['local_rows'])
                if len(locals_)!=1 or g['prix']<=10000:continue
                typ,surf,_,_=next(iter(locals_))
                if not 15<=surf<=1000:continue
                db.execute('INSERT OR REPLACE INTO ventes VALUES (?,?,?,?,?,?,?,?)',
                    (year,mutation,code,g['date'],g['prix'],surf,typ,g['adresse']))
                count+=1
            db.commit()
        finally:db.close()
    return count,url

@app.post('/api/estimation/dvf/actualiser')
def dvf_actualiser(commune: str, annee: int=2024):
    commune=commune.strip()
    if not re.fullmatch(r'\d{5}',commune):
        r=_resolve_commune(commune)
        if not r:raise HTTPException(400,'Commune non reconnue')
        commune=str(r['code'])
    if not 2019<=annee<=2026:raise HTTPException(400,'Année hors plage')
    try:
        count,url=_dvf_geo_year(commune,annee)
        return {'status':'ok','ventes_importees':count,'source':url,'message':f'{count} vente(s) simple(s) indexée(s) pour {commune} en {annee}.'}
    except Exception as exc:
        raise HTTPException(502,f'Téléchargement officiel impossible ({type(exc).__name__}) : {str(exc)[:150]}')
@app.get('/api/estimation/dvf')
def estimation_dvf(commune: str, type_bien: str, surface: float):
    commune=commune.strip()
    if _norm_name(commune) in ('lamalou les bains','lamalou les bains 34240','34240 lamalou les bains'):
        commune='34126'
    elif not re.fullmatch(r'\d{5}',commune):
        resolved=_resolve_commune(commune)
        if not resolved or not re.fullmatch(r'\d{5}',str(resolved.get('code',''))):
            raise HTTPException(400,'Commune non reconnue : vérifier le nom ou renseigner le code INSEE.')
        commune=str(resolved['code'])
    if not 12<=surface<=1000:raise HTTPException(400,'Surface habitable suspecte ou manquante : vérifier la fiche avant estimation')
    typ={'maison':'111','appartement':'121'}.get(type_bien.strip().lower())
    if not typ:raise HTTPException(400,'Seuls maisons et appartements sont pris en charge')
    diagnostics=[];candidates=[];source_url='';source_name=''
    local,local_count=_dvf_local(commune,typ,surface)
    if local:
        candidates=local;source_name='Données DGFiP géolocalisées';source_url='https://files.data.gouv.fr/geo-dvf/latest/'
    diagnostics.append({'source':'Cache DVF local','etat':'accessible' if local_count else 'vide','lignes':local_count,'comparables':len(local)})
    if len(candidates)<3:
        for year in (2025,2024,2023):
            try:
                count,url=_dvf_geo_year(commune,year)
                diagnostics.append({'source':f'DVF géolocalisées {year}','etat':'accessible','lignes':count})
                local,local_count=_dvf_local(commune,typ,surface)
                if len(local)>len(candidates):
                    candidates=local;source_name='Données DGFiP géolocalisées';source_url=url
                if len(candidates)>=3:break
            except urllib.error.HTTPError as exc:
                diagnostics.append({'source':f'DVF géolocalisées {year}','etat':'erreur_http','code':exc.code})
            except Exception as exc:
                diagnostics.append({'source':f'DVF géolocalisées {year}','etat':'connexion_impossible','detail':type(exc).__name__})
    if len(candidates)<3:
        any_access=any(d['etat']=='accessible' for d in diagnostics)
        return {'status':'insuffisant' if any_access else 'indisponible',
                'message':(f'{len(candidates)} vente(s) comparable(s) exploitable(s) : au moins 3 nécessaires.'
                           if any_access else 'Téléchargement des fichiers DVF départementaux impossible. Vérifier la connectivité de Render ou importer un fichier DVF.'),
                'source':source_url,'comparables':candidates[:30],'diagnostics':diagnostics,
                'diagnostic':' ; '.join(f"{d['source']}: {d['etat']}"+(f" ({d.get('code')})" if d.get('code') else '') for d in diagnostics)}
    vals=sorted(c['prix_m2'] for c in candidates)
    mid=lambda x:(x[(len(x)-1)//2]+x[len(x)//2])/2
    median=mid(vals)
    selected=[c for c in candidates if .65*median<=c['prix_m2']<=1.35*median]
    if len(selected)<3:
        return {'status':'insuffisant','message':'Prix trop dispersés : estimation automatique impossible.',
                'source':source_url,'comparables':candidates[:30],'diagnostics':diagnostics}
    m=mid(sorted(c['prix_m2'] for c in selected)); rnd=lambda x:math.floor(x/1000+0.5+1e-9)*1000  # V14.29 : demi-millier supérieur, comme le client
    return {'status':'indicatif','source':source_url,'source_nom':source_name,
            'comparables':selected[:30],'nombre':len(selected),'diagnostics':diagnostics,
            'periode_debut':min(str(c.get('date','')) for c in selected),'periode_fin':max(str(c.get('date','')) for c in selected),
            'prix_m2_median':round(m),'basse':rnd(m*surface*.85),
            'centrale':rnd(m*surface),'haute':rnd(m*surface*1.15),
            'avertissement':'Fourchette statistique non ajustée : état, terrain, travaux et dépendances non pris en compte. Données tierces à vérifier avant tout avis de valeur.'}

# V13.53 — Découverte d'annonces indexées. Aucune extraction de portail protégé.
# Une annonce indexée n'est pas une annonce dont la disponibilité a été vérifiée.
MARKET_DOMAINS=('seloger.com','bienici.com','leboncoin.fr','logic-immo.com',
'orpi.com','century21.fr','laforet.com','iadfrance.fr','safti.fr',
'optimhome.com','capifrance.fr','foncia.com','guy-hoquet.com',
'etreproprio.com','superimmo.com','paruvendu.fr','green-acres.fr',
'roques-immobilier.com','lamalou-immobilier.fr','groupementimmo.fr','groupement-immobilier.fr',
'immo-reseau.com','immoreseau.com','bskimmobilier.com','casagogo.fr','proprietes-privees.com',
'3gimmobilier.com','efficity.com','megagence.com','agence-immobiliere-bed arieux.fr'.replace(' ','') )

def _market_clean(s):
    import html
    return re.sub(r'\s+',' ',re.sub(r'<[^>]+>',' ',html.unescape(s or ''))).strip()

def _market_euro(s):
    # Accept 245 000 €, 245.000 €, 245000 euros and 245k €.
    pattern=r'(?<!\d)(\d{2,3}(?:[ \u00a0\u202f.]?\d{3}){1,2}|\d{5,7}|\d{2,4}\s?k)\s*(?:€|euros?)(?!\s*/\s*mois)'
    for m in re.finditer(pattern,s,re.I):
        raw=m.group(1).lower().replace(' ','').replace('\u00a0','').replace('\u202f','')
        value=int(float(raw[:-1])*1000) if raw.endswith('k') else int(re.sub(r'\D','',raw))
        if 15000<=value<=10000000:return value
    return None

def _market_area(s):
    for m in re.finditer(r'(?<!\d)(\d{2,4}(?:[.,]\d{1,2})?)\s*(?:m²|m2)\b',s,re.I):
        v=float(m.group(1).replace(',','.'))
        if 12<=v<=1000:return v
    return None

def _market_host(url):
    from urllib.parse import urlparse
    try:
        p=urlparse(url);host=(p.hostname or '').lower().removeprefix('www.')
        if p.scheme not in ('http','https'):return None
        return host if any(host==d or host.endswith('.'+d) for d in MARKET_DOMAINS) else None
    except ValueError:return None

def _market_parse_rss(xml, city, typ):
    import xml.etree.ElementTree as ET
    root=ET.fromstring(xml)
    entries=root.findall('.//item')
    out=[];stats={'extraits':len(entries),'domaines_non_retenus':0,'sans_type':0,'sans_commune':0,'doublons':0}
    seen=set()
    citykey=re.sub(r'[^a-z0-9]','',__import__('unicodedata').normalize('NFKD',city).encode('ascii','ignore').decode().lower())
    for item in entries:
        title=_market_clean(item.findtext('title'))
        description=_market_clean(item.findtext('description'))
        url=(item.findtext('link') or '').strip();host=_market_host(url)
        if not host:stats['domaines_non_retenus']+=1;continue
        combined=title+' '+description
        if not re.search(r'\b'+typ+r's?\b',combined,re.I):stats['sans_type']+=1;continue
        normalized=re.sub(r'[^a-z0-9]','',__import__('unicodedata').normalize('NFKD',combined).encode('ascii','ignore').decode().lower())
        # Require city or postal code in the indexed extract to prevent out-of-town listings.
        postal='34240' if citykey=='lamaloulesbains' else ''
        if citykey not in normalized and not (postal and postal in normalized):stats['sans_commune']+=1;continue
        from urllib.parse import urlsplit,urlunsplit
        parts=urlsplit(url);canonical=urlunsplit((parts.scheme,parts.netloc,parts.path.rstrip('/'),'',''))
        if canonical in seen:stats['doublons']+=1;continue
        seen.add(canonical)
        price=_market_euro(combined);area=_market_area(combined)
        out.append({'titre':title[:180],'description':description[:400],'url':url,
          'site':host,'prix':price,'surface':area,'prix_m2':round(price/area) if price and area else None,
          'fiabilite':'Extrait indexé : disponibilité, prix et caractéristiques non vérifiés'})
    return out,stats


def _market_city_key(value):
    import unicodedata
    return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFKD', value).encode('ascii','ignore').decode().lower())


def _market_parse_roques(page, city, typ):
    """Lire chaque carte indépendamment, sans confondre terrain et habitation."""
    import html
    rows=[];seen=set()
    citykey=_market_city_key(city)
    for block in re.findall(r'<article\b[^>]*>(.*?)</article>',page,re.S|re.I):
        links=re.findall(r'href=["\'](/vente/[^"\']+)["\']',block,re.I)
        path=next((u for u in links if re.search(r'/\d+-[^/]+/(?:maison|villa|maison-de-village|mas|propriete|appartement|studio|duplex)/\d+-',u)),None)
        if not path or path in seen:continue
        parts=path.split('/')
        if _roques_name_key(re.sub(r'^\d+-','',parts[2]).replace('-',' '))!=_roques_name_key(city):continue
        if parts[3] not in (('maison','villa','maison-de-village','mas','propriete') if typ=='maison' else ('appartement','studio','duplex')):continue
        titlematch=re.search(r'<p\b[^>]*class=["\'][^"\']*item__block--title[^"\']*["\'][^>]*>(.*?)</p>',block,re.S|re.I)
        pricematch=re.search(r'<div\b[^>]*class=["\'][^"\']*item__price[^"\']*["\'][^>]*>(.*?)</div>',block,re.S|re.I)
        if not titlematch or not pricematch:continue
        title=_market_clean(titlematch[1]);price=_market_euro(_market_clean(pricematch[1]))
        # La surface provient du titre de la carte, jamais des options terrain.
        area=_market_area(title)
        if not price or not area:continue
        if re.search(r'\b(?:vendu[e]?|sous compromis)\b',_market_clean(block),re.I):continue
        image_match=re.search(r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']',block,re.I)
        photo=urllib.parse.urljoin('https://www.roques-immobilier.com',html.unescape(image_match[1])) if image_match else ''
        if not photo.startswith('https://'):photo=''
        summary_match=re.search(r'title=(["\'])Voir le bien\s+(.*?)\1',block,re.I|re.S)
        summary=_market_clean(summary_match[2]) if summary_match else title
        seen.add(path)
        rows.append({'titre':title,'description':summary[:180],'photo':photo,'commune':city,'url':'https://www.roques-immobilier.com'+html.unescape(path),
          'site':'Roques Immobilier','prix':price,'surface':area,'prix_m2':round(price/area),
          'fiabilite':'Annonce présente sur le catalogue public ; disponibilité à confirmer auprès de l’agence',
          'consulte_le':datetime.now().isoformat(timespec='seconds')})
    return rows


def _market_parse_public(page, city, typ, source):
    import html
    bases={'IAD':'https://www.iadfrance.fr','SAFTI':'https://www.safti.fr','Superimmo':'https://www.superimmo.com'}
    out=[];seen=set();citykey=_market_city_key(city)
    for block in re.findall(r'<article\b[^>]*>(.*?)</article>',page,re.S|re.I):
        plain=_market_clean(block)
        if re.search(r'\b(?:sous compromis|sous offre|vendu[e]?)\b',plain[:400],re.I):continue
        hrefs=[html.unescape(m[1]) for m in re.findall(r'href=(["\'])(.*?)\1',block,re.S|re.I)]
        if source=='IAD':path=next((u for u in hrefs if re.match(r'/annonce/[^/]+/r\d+$',u)),None)
        elif source=='SAFTI':path=next((u for u in hrefs if re.match(r'/annonces/achat/[^/]+/[^/]+/\d+$',u)),None)
        else:path=next((u for u in hrefs if u.startswith('/annonces/achat-')),None)
        if not path or path in seen:continue
        # Filtrer la commune dans le chemin de l'annonce, pas seulement le descriptif.
        if citykey not in _market_city_key(path):continue
        if not re.search(r'/(?:annonce/)?(?:achat-)?'+typ+r'[-/]',path,re.I) and not (source=='SAFTI' and '/'+typ+'/' in path):continue
        heading=re.search(r'<h[23]\b[^>]*>(.*?)</h[23]>',block,re.S|re.I)
        title=_market_clean(heading[1]) if heading else ''
        if source=='Superimmo':title=title.split('Ter.')[0].strip(' •')
        # L'habitation est la première surface dans la carte, avant le terrain.
        area=_market_area(title) or _market_area(plain)
        price_block=re.search(r'<b\b[^>]*class=["\'][^"\']*font-rubik[^>]*>(.*?)</b>',block,re.S|re.I) if source=='Superimmo' else None
        price=_market_euro(_market_clean(price_block[1]) if price_block else plain)
        if not area or not price:continue
        photos=[]
        for tag in re.findall(r'<img\b[^>]*>',block,re.S|re.I):
            src=re.search(r'\bsrc=(["\'])(.*?)\1',tag,re.S|re.I)
            if not src:continue
            image=html.unescape(src[2]);alt=re.search(r'\balt=(["\'])(.*?)\1',tag,re.S|re.I)
            if source=='IAD' and 'images.iadfrance.fr/property/' in image:photos.append(image)
            if source=='SAFTI' and 'cdn.safti.fr/bien-photo/' in image:photos.append(image)
            if source=='Superimmo' and 'photo.superimmo.com/' in image and alt and re.search(r'maison|appartement|villa',html.unescape(alt[2]),re.I):photos.append(image)
        agency=source
        if source=='Superimmo':
            names=[_market_clean(x) for x in re.findall(r'<a\b[^>]*href=["\']/agence/[^>]*>(.*?)</a>',block,re.S|re.I)]
            name=next((x for x in names if x),'')
            if name:agency=name[:100]+' via Superimmo'
            desc=re.search(r'<p\b[^>]*class=["\'][^"\']*js-desc-truncate[^>]*>(.*?)</p>',block,re.S|re.I)
            description=_market_clean(desc[1])[:180] if desc else title
        else:description=title+' — '+city+' — '+str(area).rstrip('0').rstrip('.')+' m²'
        seen.add(path)
        out.append({'titre':title,'description':description,'site':agency,'source_recherche':source,
          'url':bases[source]+path,'photo':photos[0] if photos else '', 'commune':city,
          'prix':price,'surface':area,'prix_m2':round(price/area),'consulte_le':datetime.now().isoformat(timespec='seconds'),
          'fiabilite':'Annonce du catalogue public ; disponibilité à confirmer'})
    return out


def _market_bienici_url(typ):
    filters={'filterType':'buy','propertyType':['house' if typ=='maison' else 'flat'],
        'zoneIdsByTypes':{'zoneIds':['-164612']},'onTheMarket':[True],
        'size':100,'from':0,'sortBy':'price','sortOrder':'asc'}
    return 'https://www.bienici.com/realEstateAds.json?'+urllib.parse.urlencode({'filters':json.dumps(filters)})


def _market_parse_bienici(content,city,typ):
    data=json.loads(content);out=[];seen=set()
    for ad in data.get('realEstateAds',[]):
        if _market_city_key(str(ad.get('city','')))!=_market_city_key(city):continue
        if ad.get('propertyType')!=('house' if typ=='maison' else 'flat'):continue
        if ad.get('isSold') or ad.get('isUnderOffer') or ad.get('onTheMarket') is False:continue
        try:price=float(ad.get('price') or 0);area=float(ad.get('surfaceArea') or 0)
        except (ValueError,TypeError):continue
        if not 15000<=price<=10000000 or not 12<=area<=1000:continue
        ref=str(ad.get('id') or '')
        if not ref or ref in seen:continue
        seen.add(ref)
        photo=next((str(p.get('url','')) for p in ad.get('photos',[]) if isinstance(p,dict) and str(p.get('url','')).startswith('https://file.bienici.com/')),'')
        description=_market_clean(str(ad.get('description','')))
        # Arrêter le descriptif à une limite de mot pour garder des cartes courtes.
        if len(description)>180:description=description[:177].rsplit(' ',1)[0]+'…'
        title=_market_clean(str(ad.get('title') or 'Bien proposé à la vente'))
        title+=' — '+str(area).removesuffix('.0')+' m²'
        if ad.get('roomsQuantity'):title+=' — '+str(ad['roomsQuantity'])+' pièces'
        out.append({'titre':title,'description':description,'prix':round(price),'surface':area,
            'prix_m2':round(price/area),'site':'Bien’ici','source_recherche':'Bien’ici','commune':city,
            'photo':photo,'url':'https://www.bienici.com/annonce/'+urllib.parse.quote(ref,safe=''),
            'consulte_le':datetime.now().isoformat(timespec='seconds'),
            'fiabilite':'Annonce du catalogue public ; disponibilité à confirmer'})
    return out

@app.get('/api/estimation/annonces')
def annonces_marche(commune: str, type_bien: str, surface: float = 0):
    city=commune.strip()[:80];typ=type_bien.lower().strip()
    if not re.fullmatch(r"[A-Za-zÀ-ÿ0-9 '’\-]{2,80}",city):raise HTTPException(400,'Commune non valide')
    if typ not in ('maison','appartement'):raise HTTPException(400,'Type de bien non pris en charge')
    if not 0<=surface<=20000:raise HTTPException(400,'Surface non valide')
    domains=[('Roques Immobilier','roques-immobilier.com'),('IAD','iadfrance.fr'),('SAFTI','safti.fr'),
      ('SeLoger','seloger.com'),('Leboncoin','leboncoin.fr'),('Bien’ici','bienici.com'),('Agences locales','')]
    links=[{'nom':name,'url':'https://www.google.com/search?'+urllib.parse.urlencode({'q':
        (f'site:{domain} ' if domain else '')+f'"{city}" {typ} vente'})} for name,domain in domains]
    rows=[];diag=[]
    if _market_city_key(city)=='lamaloulesbains':
        from concurrent.futures import ThreadPoolExecutor
        sources=[('Roques Immobilier','https://www.roques-immobilier.com/vente/4-lamalou-les-bains/1'),
          ('IAD','https://www.iadfrance.fr/annonces/lamalou-les-bains-34240/vente/'+typ),
          ('SAFTI','https://www.safti.fr/annonces/achat/'+typ+'/lamalou-les-bains-34240'),
          ('Superimmo','https://www.superimmo.com/achat/'+typ+'/languedoc-roussillon/herault/lamalou-les-bains-34240'),
          ('Bien’ici',_market_bienici_url(typ))]
        def load_source(entry):
            name,url=entry
            try:
                req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0','Accept':'text/html'})
                with urllib.request.urlopen(req,timeout=12) as response:page=response.read(2500000).decode('utf-8',errors='replace')
                found=(_market_parse_bienici(page,city,typ) if name=='Bien’ici' else
                    _market_parse_roques(page,city,typ) if name=='Roques Immobilier' else _market_parse_public(page,city,typ,name))
                return found,{'source':name,'etat':'accessible','retenus':len(found)}
            except Exception as exc:return [],{'source':name,'etat':'indisponible','detail':type(exc).__name__}
        with ThreadPoolExecutor(max_workers=5) as pool:
            for found,diagnostic in pool.map(load_source,sources):rows.extend(found);diag.append(diagnostic)
        # Conserver une seule occurrence des mêmes prix et surface dans la commune.
        # Il s'agit de doublons probables, l'identité précise du bien reste à vérifier.
        unique={}
        for row in rows:
            key=(row['prix'],row['surface'])
            if key not in unique:unique[key]=row
        rows=list(unique.values())
    else:diag.append({'source':'Catalogues directs','etat':'commune_non_couverte'})
    if surface:rows.sort(key=lambda row:abs(row['surface']-surface))
    message=(f'{len(rows)} annonce(s) de {typ} repérée(s) à {city} sur {sum(d.get("retenus",0)>0 for d in diag)} source(s), après retrait des doublons probables.' if rows else
        'Aucune annonce récupérée automatiquement. Les liens ci-dessous restent disponibles pour rechercher et ajouter des comparables.')
    return {'status':'resultats' if rows else 'aucun_resultat','annonces':rows,'recherches_agences':links,
        'message':message,'diagnostics':diag,
        'limites':'Catalogues consultés à Lamalou-les-Bains : Roques Immobilier, IAD, SAFTI, Superimmo et Bien’ici. Résultats non exhaustifs ; autres communes par liens. Doublons résiduels possibles. Prix affichés, disponibilité à confirmer ; aucune intégration automatique au calcul DVF.'}


_ROQUES_GEO_CACHE={}
def _roques_name_key(name):
    text=re.sub(r'\bst\b','saint',name.lower())
    text=re.sub(r'\bste\b','sainte',text)
    return _market_city_key(text)


def _roques_discovery():
    import time
    from concurrent.futures import ThreadPoolExecutor
    if _ROQUES_GEO_CACHE.get('expires',0)>time.monotonic():return _ROQUES_GEO_CACHE['data']
    urls=['https://www.roques-immobilier.com/sitemap.xml']+[
        'https://geo.api.gouv.fr/departements/'+dept+'/communes?fields=nom,code,centre&format=json' for dept in ('34','12','81')]
    def load(url):
        try:
            req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'})
            with urllib.request.urlopen(req,timeout=10) as r:return r.read(3000000).decode('utf-8')
        except Exception:return ''
    with ThreadPoolExecutor(max_workers=4) as pool:pages=list(pool.map(load,urls))
    if not pages[0]:raise HTTPException(503,'Catalogue des communes Roques indisponible')
    towns=sorted(set(re.findall(r'/vente/(\d+-[^/<]+)/',pages[0])))
    geo=[]
    for page in pages[1:]:
        try:geo.extend(json.loads(page) if page else [])
        except ValueError:pass
    if not geo:raise HTTPException(503,'Coordonnées des communes indisponibles')
    data=(towns,geo);_ROQUES_GEO_CACHE.update(data=data,expires=time.monotonic()+900);return data


def _roques_distance(a,b):
    lon1,lat1,lon2,lat2=map(math.radians,[a[0],a[1],b[0],b[1]])
    d=math.sin((lat2-lat1)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 6371*2*math.asin(min(1,math.sqrt(d)))


@app.get('/api/estimation/roques')
def roques_similaires(commune:str,type_bien:str,prix:float=0,surface:float=0):
    if type_bien not in ('maison','appartement'):raise HTTPException(400,'Préciser le type de bien')
    if not 0<=surface<=20000:raise HTTPException(400,'Surface non valide')
    towns,geo=_roques_discovery()
    target=next((x for x in geo if str(x.get('code'))==commune.strip() or _roques_name_key(x.get('nom',''))==_roques_name_key(commune)),None)
    if not target or not target.get('centre'):raise HTTPException(400,'Commune non reconnue pour la recherche de proximité')
    center=target['centre']['coordinates'];catalog=[]
    for slug in towns:
        name=re.sub(r'^\d+-','',slug).replace('-',' ')
        town=next((x for x in geo if _roques_name_key(x.get('nom',''))==_roques_name_key(name)),None)
        if not town or not town.get('centre'):continue
        distance=_roques_distance(center,town['centre']['coordinates'])
        if distance<=20 or town['code']==target['code']:catalog.append((0 if town['code']==target['code'] else distance,town,slug))
    catalog.sort(key=lambda x:(x[0],x[1]['nom']));rows=[];seen=set();diagnostics=[]
    for distance,town,slug in catalog:
        if len(rows)>=4:break
        url='https://www.roques-immobilier.com/vente/'+slug+'/1'
        try:
            req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'})
            with urllib.request.urlopen(req,timeout=10) as r:page=r.read(2500000).decode('utf-8',errors='replace')
            found=_market_parse_roques(page,town['nom'],type_bien)
            # En cas de pagination, consulter les pages suivantes si le premier
            # lot ne suffit pas à compléter les quatre places restantes.
            pages=sorted(set(int(x) for x in re.findall(r'/vente/'+re.escape(slug)+r'/(\d+)(?:[?"\'])',page)))
            for number in pages:
                if number<=1 or number>5:continue
                try:
                    with urllib.request.urlopen('https://www.roques-immobilier.com/vente/'+slug+'/'+str(number),timeout=10) as r:extra=r.read(2500000).decode('utf-8',errors='replace')
                    found.extend(_market_parse_roques(extra,town['nom'],type_bien))
                except Exception:diagnostics.append({'commune':town['nom'],'etat':'page_indisponible'})
            found.sort(key=lambda x:(abs(x['surface']/surface-1) if surface>0 else 0,str(x.get('url',''))))
            for row in found:
                if row['url'] in seen:continue
                seen.add(row['url']);row['distance_km']=round(distance,1)
                row['description']=town['nom']+(' — même commune' if distance==0 else ' — à '+str(round(distance,1))+' km à vol d’oiseau')+' · '+row['description']
                rows.append(row)
                if len(rows)>=4:break
            diagnostics.append({'commune':town['nom'],'distance_km':round(distance,1),'etat':'accessible','retenus':len(found)})
        except Exception:diagnostics.append({'commune':town['nom'],'etat':'indisponible'})
    return {'annonces':rows,'diagnostics':diagnostics,'commune':target['nom'],
        'message':str(len(rows))+' annonce(s) Roques sélectionnée(s). Commune du bien prioritaire, puis communes par distance croissante dans un rayon de 20 km. Type identique et surface la plus proche dans chaque commune ; prix estimé non utilisé. État, étage et prestations à vérifier. Distances à vol d’oiseau entre centres des communes.'}


# V13.87 — consultation officielle d'urbanisme sur la géométrie de chaque parcelle.
def _urbanisme_kind(props, details=None):
    details=details or {}
    kind=str(details.get('type') or props.get('du_type') or '').upper()
    if kind=='PLU' and (details.get('grid',{}).get('type')=='epci' or re.fullmatch(r'\d{9}',str(props.get('grid_name') or ''))):kind='PLUI'
    return {'PLUI':'PLUi','PLU':'PLU','CC':'Carte communale','PSMV':'PSMV','POS':'POS'}.get(kind,kind or 'Type non renseigné')

def _urbanisme_intersections(features, parcel):
    from shapely.geometry import shape
    from shapely import make_valid
    result=[]
    for feature in features:
        if not isinstance(feature,dict) or not feature.get('geometry'):continue
        geometry=make_valid(shape(feature['geometry']))
        fraction=parcel.intersection(geometry).area/parcel.area
        # Les limites communes seules ne sont pas un zonage de la parcelle.
        if fraction>0.000001:result.append((feature.get('properties') or {},min(1.,fraction)))
    return result

@app.get('/api/urbanisme/parcelle')
def urbanisme_parcelle(commune:str, section:str, numero:str):
    from concurrent.futures import ThreadPoolExecutor,as_completed
    from shapely.geometry import shape
    from shapely import make_valid
    if not re.fullmatch(r'[A-Za-z0-9]{1,3}',section.strip()) or not re.fullmatch(r'\d{1,4}',numero.strip()) or int(numero)<=0:
        raise HTTPException(400,'Section ou numéro de parcelle invalide.')
    query=commune.strip()
    resolved={'code':query,'name':query} if re.fullmatch(r'(?:\d{5}|2[AB]\d{3})',query) else _resolve_commune(query)
    if not resolved or not resolved.get('code'):raise HTTPException(400,'Commune non reconnue.')
    code=str(resolved['code'])
    result={'commune':resolved.get('name') or query,'code_insee':code,'section':section.upper().lstrip('0') or section.upper(),
            'numero':str(int(numero)),'consulted_at':datetime.now().astimezone().isoformat(timespec='seconds'),
            'documents':[],'zones':[],'regime':'Non déterminé','diagnostics':{},'status':'incomplet',
            'source':'IGN API Carto / Géoportail de l’urbanisme','source_url':'https://www.geoportail-urbanisme.gouv.fr/',
            'note':'Les parts de zonage sont approximatives. Consulter les règlements liés et les prescriptions applicables ; le zonage seul ne vaut pas autorisation de construire.'}
    try:
        feature,sec,no=_fetch_parcel(code,section,numero)
    except Exception:
        result.update(status='indisponible',message='Service cadastral indisponible : consultation impossible pour cette parcelle.');return result
    if not feature:
        result.update(status='parcelle_introuvable',message='Parcelle non trouvée : aucun régime ni zonage attribué.');return result
    result['section']=re.sub(r'^0(?=[A-Z]$)','',sec);result['numero']=str(int(no))
    try:parcel=make_valid(shape(feature['geometry']))
    except Exception:
        result.update(status='indisponible',message='Géométrie cadastrale inexploitable.');return result
    if parcel.is_empty or parcel.area<=0:
        result.update(status='indisponible',message='Géométrie cadastrale inexploitable.');return result
    geom=json.dumps(feature['geometry'],separators=(',',':'))
    urls={ep:'https://apicarto.ign.fr/api/gpu/'+ep+'?'+urllib.parse.urlencode({'geom':geom}) for ep in ('document','zone-urba','secteur-cc')}
    urls['municipality']='https://apicarto.ign.fr/api/gpu/municipality?'+urllib.parse.urlencode({'insee':code})
    fetched={}
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs={pool.submit(get_json,url,12):ep for ep,url in urls.items()}
        for job in as_completed(jobs):
            ep=jobs[job]
            try:
                data=job.result()
                if not isinstance(data,dict) or not isinstance(data.get('features'),list):raise ValueError('Format inattendu')
                if data.get('numberReturned') and not data['features']:raise ValueError('Réponse tronquée')
                if data.get('numberMatched') and str(data['numberMatched']).isdigit() and int(data['numberMatched'])>len(data['features']):raise ValueError('Réponse tronquée')
                fetched[ep]=data['features'];result['diagnostics'][ep]='accessible'
            except Exception:result['diagnostics'][ep]='indisponible'
    try:doc_rows=_urbanisme_intersections(fetched.get('document',[]),parcel)
    except Exception:doc_rows=[];result['diagnostics']['document']='géométrie inexploitable'
    details_by_id={}
    for props,share in doc_rows:
        if str(props.get('gpu_status') or 'production')!='production':continue
        ident=str(props.get('gpu_doc_id') or props.get('id') or '')
        if not re.fullmatch(r'[a-fA-F0-9-]{32,36}',ident):continue
        if ident in details_by_id:continue
        try:
            details=get_json('https://www.geoportail-urbanisme.gouv.fr/api/document/'+ident+'/details',10)
            if not isinstance(details,dict):raise ValueError()
            result['diagnostics']['métadonnées '+ident]='accessible'
        except Exception:
            details={};result['diagnostics']['métadonnées '+ident]='indisponible'
        details_by_id[ident]=details
        if (details.get('effectiveStatus') and details['effectiveStatus']!='EN_VIGUEUR') or (details.get('legalStatus') and details['legalStatus']!='APPROVED') or details.get('notEnforceable') is True:
            result['diagnostics']['document '+ident]='Document publié non en vigueur : vérification nécessaire'
            continue
        document={'id':ident,'type':_urbanisme_kind(props,details),'name':props.get('name') or details.get('originalName') or '',
                  'title':details.get('title') or props.get('grid_title') or '',
                  'legal_status':details.get('legalStatus') or 'Non renseigné',
                  'effective_status':details.get('effectiveStatus') or 'Non confirmé par les métadonnées',
                  'publication_date':details.get('publicationDate') or props.get('gpu_timestamp') or '',
                  'url':'https://www.geoportail-urbanisme.gouv.fr/document/by-id/'+ident}
        result['documents'].append(document)
    docs={d['id']:d for d in result['documents']}
    for ep in ('zone-urba','secteur-cc'):
        try:rows=_urbanisme_intersections(fetched.get(ep,[]),parcel)
        except Exception:rows=[];result['diagnostics'][ep]='géométrie inexploitable'
        grouped={}
        for props,share in rows:
            ident=str(props.get('gpu_doc_id') or '')
            if ident in details_by_id and ident not in docs:continue
            label=str(props.get('libelle') or props.get('typezone') or props.get('typesect') or 'Secteur non renseigné')
            key=(ident,label)
            if key in grouped:grouped[key]['part_percent']=min(100,round(grouped[key]['part_percent']+share*100,2));continue
            url=props.get('urlfic') or ''
            if not re.match(r'^https://(?:[a-z0-9-]+\.)*(?:gouv\.fr|ign\.fr)/',url,re.I):url=''
            filename=props.get('nomfic') or ''
            materials=details_by_id.get(ident,{}).get('writingMaterials') or {}
            candidate=materials.get(filename)
            if candidate and str(candidate).startswith(('https://www.geoportail-urbanisme.gouv.fr/','https://data.geopf.fr/')):url=candidate
            doc=docs.get(ident,{})
            doc_code=re.match(r'^(\d{5})_',str(doc.get('name') or ''))
            if doc_code and filename and not re.search(r'[/\\]',filename) and 'geoportail-urbanisme.gouv.fr/api/document/' in url:
                url='https://data.geopf.fr/annexes/gpu/documents/DU_'+doc_code[1]+'/'+ident+'/'+urllib.parse.quote(filename)
            grouped[key]={'label':label,'description':props.get('libelong') or '',
                          'category':props.get('typezone') or props.get('typesect') or '',
                          'part_percent':round(share*100,2),'document_id':ident,
                          'approval_date':props.get('datappro') or '', 'regulation_url':url,
                          'regulation_file':filename,'source_layer':ep}
        result['zones'].extend(grouped.values())
    result['zones'].sort(key=lambda z:(z['document_id'],z['label']))
    for doc in result['documents']:
        if doc['id']=='b0c691e5b1d1045d7a3f0e86535dca3c' and doc['name']=='34126_PLU_20170307':
            doc['url']='https://data.geopf.fr/annexes/gpu/documents/DU_34126/'+doc['id']+'/34126_reglement_20170307.pdf'
            result['source_url']='https://www.grandorb.fr/Urbanisme/Les-documents-approuve-s/1/5045.html'
            result['source']='Grand Orb — documents approuvés / données GPU-IGN'
    municipalities=[f.get('properties') or {} for f in fetched.get('municipality',[]) if str((f.get('properties') or {}).get('insee'))==code]
    if municipalities and str(result['commune'])==code:result['commune']=municipalities[0].get('name') or code
    rnu=any(p.get('is_rnu') is True and p.get('is_deleted') is not True for p in municipalities)
    if rnu and (docs or result['zones'] or doc_rows):
        result['regime']='Informations contradictoires';result['message']='Documents publiés et indicateur RNU simultanés : vérifier auprès du service urbanisme.'
    elif docs:
        result['regime']=' / '.join(dict.fromkeys(d['type'] for d in result['documents']))
        result['message']='Document(s) officiel(s) publié(s) identifié(s) sur la parcelle.'
        layers=['document','zone-urba','secteur-cc']
        result['status']='ok' if result['zones'] and all(value=='accessible' for value in result['diagnostics'].values()) else 'incomplet'
    elif rnu and result['diagnostics'].get('document')=='accessible' and not doc_rows:
        result['regime']='RNU';result['status']='ok';result['message']='Commune indiquée au règlement national d’urbanisme par le GPU. Pas de zonage PLU à attribuer.'
    else:
        result['message']='Régime non déterminé avec les données disponibles. Une absence de document ne permet pas de conclure au RNU.'
    if result['regime']=='RNU':result['zones']=[]
    if not result['zones']:
        result['zoning_message']='Sans zonage PLU sous RNU.' if result['regime']=='RNU' else ('Service de zonage indisponible ou incomplet.' if any(result['diagnostics'].get(ep)!='accessible' for ep in ('zone-urba','secteur-cc')) else 'Aucun zonage surfacique trouvé sur la parcelle dans les données publiées.')
    return result

# V14.04 — état fibre à l’adresse exacte, source publique départementale.
_FIBRE_DATASET='https://www.herault-data.fr/explore/dataset/ipe-deploiement-fibre-optique-par-immeuble/'
_FIBRE_API='https://www.herault-data.fr/api/explore/v2.1/catalog/datasets/ipe-deploiement-fibre-optique-par-immeuble/records'
_fibre_cache={}
def _fibre_address(value):
    text=_norm_name(re.sub(r'\s+\d{5}\b.*$','',value or ''))
    aliases={'av':'avenue','ave':'avenue','bd':'boulevard','bld':'boulevard','imp':'impasse','che':'chemin','rte':'route','st':'saint','ste':'sainte'}
    text=re.sub(r'^(\d+)([a-z])\b',r'\1 \2',text)
    return ' '.join(aliases.get(word,word)for word in text.split())

@app.get('/api/fibre/eligibilite')
def fibre_eligibilite(address:str='',commune:str='',postcode:str='',insee:str=''):
    import time
    address=address.strip()[:250];commune=commune.strip()[:120];postcode=postcode.strip()[:5];insee=insee.strip()[:5]
    checked=datetime.now().astimezone().isoformat(timespec='seconds')
    source_url=_FIBRE_DATASET+'raccordement/?'+urllib.parse.urlencode({'q':address+' '+commune})
    base={'status':'inconnu','source':'Département de l’Hérault — Hérault Data (données IPE)','source_url':source_url,'checked_at':checked,'address_requested':address,'commune_requested':commune,'official_test_url':'https://numerique.herault.fr/1595-testez-votre-eligibilite.htm','national_source_url':'https://maconnexioninternet.arcep.fr/'}
    if not address or not commune:return {**base,'message':'Renseignez l’adresse complète et la commune avant la vérification.'}
    if postcode and not postcode.startswith('34'):return {**base,'status':'non_couvert','message':'La source automatique intégrée couvre l’Hérault. Consultez Ma connexion internet (Arcep) pour cette adresse.'}
    city=commune if re.fullmatch(r'34\d{3}',commune)else re.sub(r'\b\d{5}\b','',commune).strip(' ,')
    wanted=_fibre_address(address)
    city_norm=_fibre_address(city)
    if wanted.endswith(' '+city_norm):wanted=wanted[:-(len(city_norm)+1)].strip()
    if not re.match(r'^\d+[a-z]?\s+',wanted):return {**base,'message':'Une adresse avec numéro et voie est nécessaire pour éviter de confondre deux immeubles.'}
    key=(wanted,_norm_name(city),postcode,insee)
    if key in _fibre_cache and time.monotonic()-_fibre_cache[key][0]<21600:return {**_fibre_cache[key][1],'cache_reused':True}
    # Recherche limitée à la commune et à un mot de la voie ; correspondance stricte ensuite.
    words=[w for w in wanted.split()if len(w)>3 and not w.isdigit()]
    token=words[-1]if words else wanted
    city_filter='codeinseeimmeuble='+str(int(insee))if re.fullmatch(r'34\d{3}',insee)else('codeinseeimmeuble='+str(int(city))if re.fullmatch(r'34\d{3}',city)else'search(communeimmeuble, '+json.dumps(city,ensure_ascii=False)+')')
    where=city_filter+' AND search(adresse_complete, '+json.dumps(token,ensure_ascii=False)+')'
    try:
        data=get_json(_FIBRE_API+'?'+urllib.parse.urlencode({'where':where,'limit':100}),timeout=12)
        rows=data.get('results',[])
        if int(data.get('total_count',len(rows)))>len(rows):return {**base,'message':'Recherche trop large : adresse à préciser ; aucun résultat attribué automatiquement.'}
        def same_city(r):
            return str(r.get('codeinseeimmeuble',''))==city if re.fullmatch(r'34\d{3}',city) else _norm_name(r.get('communeimmeuble',''))==_norm_name(city)
        local=[r for r in rows if same_city(r)and(not postcode or re.search(r'\b'+re.escape(postcode)+r'\b',r.get('adresse_complete','')))]
        matches=[r for r in local if _fibre_address(r.get('adresse_complete',''))==wanted]
        def candidate(r):
            building=r.get('identifiantimmeuble')or''
            return {'address':r.get('adresse_complete')or'', 'building':building or'Non précisé','source_status':r.get('eligibilite')or'', 'source_date':r.get('date_de_mise_a_jour')or'Non précisée','source_comment':r.get('commentaire')or'', 'map_url':_FIBRE_DATASET+'raccordement/?'+urllib.parse.urlencode({'refine.identifiantimmeuble':building})}

        if not matches:
            # Do not erase a building suffix. Ask the user to confirm the published address.
            number=re.match(r'^\d+',wanted).group(0)
            candidates=[r for r in local if re.match(r'^'+re.escape(number)+r'\b',_fibre_address(r.get('adresse_complete','')))]
            if candidates:return {**base,'status':'adresse_a_confirmer','message':'Adresse non identique dans la source : confirmez l’adresse publiée et le bâtiment ci-dessous. Aucun statut attribué automatiquement.','matches':[candidate(r)for r in candidates[:10]]}
            def street(value):return re.sub(r'^\d+\s+(?:(?:bis|ter|quater|[a-z])\s+)?','',_fibre_address(value))
            street_candidates=[r for r in local if street(r.get('adresse_complete',''))==street(address)]
            if street_candidates:return {**base,'status':'batiment_a_identifier','message':'Le numéro demandé est absent du référentiel fibre. Des bâtiments de cette voie sont publiés sous d’autres numéros. Identifiez le même bâtiment sur la carte avant de confirmer ; aucun statut n’est attribué automatiquement.','number_mismatch':True,'matches':[candidate(r)for r in street_candidates[:10]]}


        if len(matches)!=1:return {**base,'status':'ambigu'if matches else'inconnu','message':('Plusieurs immeubles correspondent : vérifiez le bâtiment sur la carte officielle.'if matches else'Adresse exacte non retrouvée dans cette source. Cela ne signifie pas que le logement est inéligible.'),'matches':[candidate(r)for r in matches[:10]]}
        row=matches[0];label=str(row.get('eligibilite')or'');norm=_norm_name(label)
        status='sur_demande'if'raccordable a la demande'in norm else'non_encore_eligible'if'non'in norm and'eligible'in norm else'eligible'if norm=='eligible'else'inconnu'
        result={**base,'status':status,'source_status':label,'source_comment':row.get('commentaire')or'','source_date':row.get('date_de_mise_a_jour')or'Non précisée','source_address':row.get('adresse_complete')or'','building':row.get('identifiantimmeuble')or'Non précisé','message':'État publié à l’adresse par la source ; le raccordement dans le logement et les offres actuelles des opérateurs restent à vérifier.'}
        if len(_fibre_cache)>=256:_fibre_cache.pop(next(iter(_fibre_cache)))
        _fibre_cache[key]=(time.monotonic(),result)
        return result
    except Exception:
        return {**base,'status':'indisponible','message':'La source publique ne répond pas. Éligibilité non vérifiée ; consultez la carte officielle ou réessayez.'}

# Inventaire local uniquement : aucune route publique de liste/suppression des dossiers.
def audit_legacy_storage():
    return [{'dossier':folder.name,'fichiers':sum(1 for x in folder.iterdir() if x.is_file()),'octets':sum(x.stat().st_size for x in folder.iterdir() if x.is_file())} for folder in DATA.glob('EST-*') if folder.is_dir()]
if __name__=='__main__':
    import sys
    if '--audit-storage' in sys.argv:print(json.dumps(audit_legacy_storage(),ensure_ascii=False,indent=2))
