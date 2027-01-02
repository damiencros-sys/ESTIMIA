
const $=s=>document.querySelector(s);
let recognition=null, recognizing=false, photoFiles=[];

function setStatus(id,msg){$(id).textContent=msg}
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}

$('#photos').addEventListener('change',e=>{
  photoFiles=[...e.target.files].slice(0,60);
  const g=$('#gallery'); g.innerHTML='';
  photoFiles.forEach(f=>{const im=document.createElement('img');im.src=URL.createObjectURL(f);im.alt=f.name;g.appendChild(im)});
  setStatus('#photoStatus',photoFiles.length?`${photoFiles.length} photo(s) prête(s) pour ce dossier.`:'');
});

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

let dictationHistory=[];
function persistDictations(){
 const field=document.querySelector('#dictationSessionsJSON');
 if(field){field.value=JSON.stringify(dictationHistory);field.dispatchEvent(new Event('input',{bubbles:true}));}
}
function restoreDictations(){
 $('#notes').value=normalizeElectricalPhrase($('#notes').value);
 try{const a=JSON.parse(document.querySelector('#dictationSessionsJSON')?.value||'[]');dictationHistory=Array.isArray(a)?a:[];}catch{dictationHistory=[];}
 const priorHistory=JSON.stringify(dictationHistory);
 dictationHistory=dictationHistory.map(x=>({...x,cleaned:normalizeElectricalPhrase(x.cleaned),before:normalizeElectricalPhrase(x.before)}));
 if(JSON.stringify(dictationHistory)!==priorHistory)persistDictations();
 // Dossiers anciens : préserver la transcription existante dans l'historique.
 const oldText=$('#notes')?.value?.trim()||'';
 if(!dictationHistory.length&&oldText){
   dictationHistory=[{before:'',raw:oldText,cleaned:oldText,date:null,legacy:true}];
   persistDictations();
 }
 renderHistory();
}

document.addEventListener('estimia:dictations-restored',()=>{restoreDictations();if(!recognizing)recordingButtons(dictationHistory.length?'ready':'idle')});


function normalizeElectricalPhrase(text){
 return String(text||'').replace(/\bremise\s+(?:[ée]normes?|en\s+normes?)\s+[ée]lectriques?\b/gi,'remise aux normes électriques');
}
// V14.20 — lexique immobilier (static/lexique_immobilier.json), tolérant aux
// pannes : absent, illisible ou invalide, la dictée fonctionne comme avant.
// Corrections sûres uniquement ; aucun nom propre n'est corrigé en silence.
let estimiaLexique=null;
function applyLexiqueCorrections(text,lexique){
  let x=String(text||'');
  if(!lexique||typeof lexique!=='object')return x;
  const apply=(list,contextual)=>{
    if(!Array.isArray(list))return;
    for(const c of list){
      if(!c||typeof c.motif!=='string'||typeof c.remplacement!=='string')continue;
      let rx;try{rx=new RegExp(c.motif,'gi');}catch{continue;}
      if(!contextual||!c.contexte||c.contexte==='toujours'){x=x.replace(rx,c.remplacement);continue;}
      let ctx;try{ctx=new RegExp(c.contexte,'i');}catch{continue;}
      const fenetre=Number(c.fenetre)>0?Number(c.fenetre):60;
      x=x.replace(rx,function(match){
        const whole=arguments[arguments.length-1],offset=arguments[arguments.length-2];
        const around=whole.slice(Math.max(0,offset-fenetre),offset+match.length+fenetre);
        return ctx.test(around)?match.replace(new RegExp(c.motif,'i'),c.remplacement):match;
      });
    }
  };
  apply(lexique.corrections_sures,false);
  apply(lexique.corrections_contextuelles,true);
  return x;
}
function loadEstimiaLexique(){
  try{
    fetch('/static/lexique_immobilier.json?v=14.30')
      .then(r=>r.ok?r.json():null)
      .then(j=>{if(j&&typeof j==='object')estimiaLexique=j;})
      .catch(()=>{estimiaLexique=null;});
  }catch{estimiaLexique=null;}
}
loadEstimiaLexique();
function cleanDictation(text){
  let x=applyLexiqueCorrections(normalizeElectricalPhrase(text),estimiaLexique).trim();
  x=x.replace(/\b(?:euh+|heu+|hum+|hmm+)\b[,.…]*/gi,' ');
  x=x.replace(/\s+/g,' ').trim();
  x=x.replace(/\b([\p{L}\d'-]{2,})\s+\1\b/giu,'$1');
  return x.trim();
}
// V13.89 — chaque séquence reste modifiable, même après réouverture du dossier.
function historyText(){return dictationHistory.map(d=>String(d.cleaned||'').trim()).filter(Boolean).join(' ')}
function rebaseDictations(){
 let before='';
 for(const d of dictationHistory){d.before=before;before=(before+' '+String(d.cleaned||'').trim()).trim()}
 return before;
}
function syncNotesToHistory(){
 if(recognizing||recordStopping)return;
 const current=$('#notes').value,previous=historyText();
 if(current===previous)return;
 if(!dictationHistory.length){
   if(current.trim())dictationHistory.push({before:'',raw:current,cleaned:current,date:null,legacy:true});
 }else{
   // Reporter une correction du texte complet dans les séquences touchées,
   // sans écraser les corrections manuelles lors d'une édition de l'historique.
   let start=0,oldEnd=previous.length,newEnd=current.length;
   while(start<oldEnd&&start<newEnd&&previous[start]===current[start])start++;
   while(oldEnd>start&&newEnd>start&&previous[oldEnd-1]===current[newEnd-1]){oldEnd--;newEnd--}
   const delta=newEnd-oldEnd;
   const boundary=n=>n<=start?n:n>=oldEnd?n+delta:newEnd;
   let offset=0,last=0;
   const values=dictationHistory.map(d=>String(d.cleaned||'').trim());
   values.forEach((value,i)=>{
     offset+=value.length;
     if(value&&values.slice(i+1).some(Boolean))offset++;
     const end=i===values.length-1?current.length:Math.max(last,boundary(offset));
     dictationHistory[i].cleaned=current.slice(last,end).trim();last=end;
   });
 }
 rebaseDictations();persistDictations();renderHistory();
}
function renderHistory(){
  const b=$('#dictationHistory');
  if(!b) return;
  b.innerHTML=dictationHistory.length
    ? dictationHistory.map((d,i)=>`<div class="historyItem"><small>Dictée ${i+1}${d.date?' — '+new Date(d.date).toLocaleString('fr-FR',{dateStyle:'short',timeStyle:'short'}):''}</small><label for="dictationEdit${i}">Texte de la dictée ${i+1}</label><textarea id="dictationEdit${i}" data-dictation-index="${i}" rows="3" spellcheck="true" aria-label="Modifier la dictée ${i+1}"${recognizing||recordStopping?' disabled':''}>${esc(d.cleaned)}</textarea></div>`).join('')
    : '<div class="empty">Aucune dictée.</div>';
}
$('#dictationHistory')?.addEventListener('input',e=>{
 const field=e.target.closest('textarea[data-dictation-index]');
 if(!field)return;
 if(recognizing||recordStopping){setStatus('#recordStatus','Termine la dictée en cours avant de modifier l’historique.');return}
 const index=Number(field.dataset.dictationIndex),item=dictationHistory[index];
 if(!item)return;
 item.cleaned=field.value;item.modified=new Date().toISOString();
 $('#notes').value=rebaseDictations();persistDictations();
 $('#notes').dispatchEvent(new Event('input',{bubbles:true}));
 setStatus('#recordStatus','✓ Dictée '+(index+1)+' corrigée. Clique sur « Transformer en fiche » pour actualiser la fiche.');
});
function appendTranscript(text){
  syncNotesToHistory();
  const cleaned=cleanDictation(text);
  if(!cleaned) return;
  const n=$('#notes');
  const before=n.value;
  n.value=(n.value.trim()+' '+cleaned).trim();
  dictationHistory.push({before,raw:text,cleaned,date:new Date().toISOString()});
  persistDictations();
  n.dispatchEvent(new Event('input',{bubbles:true}));
  renderHistory();
}


let liveFinal='',liveInterim='',liveBefore='',recordStopping=false;
// V14.30 : état d'erreur et de repli de la dictée. Le lexique envoyé à
// recognition.phrases peut faire échouer le moteur de façon asynchrone
// (erreur phrases-not-supported, non couverte par le try/catch synchrone) :
// on réessaie alors une seule fois, avec une instance propre sans lexique.
// L'erreur réelle reste affichée après onend au lieu d'être écrasée par
// « Aucune parole reconnue dans cette séquence ».
let dictationError=null,dictationUsedPhrases=false,dictationFallbackTried=false,dictationPendingFallback=false,dictationBaseFinal='';
const DICTATION_ERRORS={
 'not-allowed':'Micro non autorisé pour ce site. Vérifie l’autorisation du micro dans Chrome.',
 'service-not-allowed':'Service de reconnaissance vocale non autorisé.',
 'no-speech':'Aucune parole détectée.',
 'network':'Reconnaissance vocale indisponible (réseau ou service Chrome injoignable).',
 'audio-capture':'Micro introuvable ou inaccessible. Vérifie le casque/micro sélectionné.',
 'phrases-not-supported':'Lexique immobilier non pris en charge par le moteur de reconnaissance.',
 'language-not-supported':'Langue de dictée non prise en charge par ce navigateur.',
 'bad-grammar':'Grammaire de reconnaissance refusée par le moteur.',
 'aborted':'Dictée interrompue.'
};
function dictationErrorMessage(code){
 return '⚠️ '+(DICTATION_ERRORS[code]||'Erreur de dictée.')+' (code : '+code+')';
}
function recordingButtons(mode){
 const start=$('#record'),stop=$('#finishDictation'),again=$('#newDictation');
 const hasText=!!$('#notes')?.value?.trim()||dictationHistory.length>0;
 if(start){start.hidden=(mode==='recording'||hasText);start.textContent='🎙️ Démarrer la dictée';}
 if(stop)stop.hidden=(mode!=='recording');
 if(again)again.hidden=(mode==='recording'||!hasText);
 document.querySelectorAll('#dictationHistory textarea').forEach(el=>{el.disabled=mode==='recording'||recordStopping});

}
function commitCurrentDictation(){
 const text=(dictationBaseFinal+' '+liveFinal+' '+liveInterim).trim();
 const error=dictationError;
 liveFinal='';liveInterim='';dictationBaseFinal='';dictationError=null;
 dictationUsedPhrases=false;dictationFallbackTried=false;dictationPendingFallback=false;
 if(text){
   // Append only once; preserve the previous text and any manual corrections.
   appendTranscript(text);
 }
 if(error){
   // V14.30 : l'erreur reste visible, même si un texte partiel est conservé.
   setStatus('#recordStatus',dictationErrorMessage(error)+(text?' Séquence partielle conservée.':' Réessaie la dictée ou écris le texte.'));
 }else if(text){
   setStatus('#recordStatus','✓ Séquence enregistrée. Tu peux ajouter une nouvelle dictée.');
 }else{
   setStatus('#recordStatus','Aucune parole reconnue dans cette séquence.');
 }
 recordingButtons('ready');
}
function startRecognition(usePhrases){
 const instance=new SpeechRecognition();
 recognition=instance;
 instance.lang='fr-FR';instance.continuous=true;instance.interimResults=true;
 dictationUsedPhrases=false;
 if(usePhrases){
   // V14.20 : boosting du vocabulaire immobilier si le navigateur le permet
   // (SpeechRecognitionPhrase, Chrome récent). Détection de fonctionnalité.
   try{
     const Phrase=window.SpeechRecognitionPhrase;
     const boost=estimiaLexique&&Array.isArray(estimiaLexique.phrases_boost)?estimiaLexique.phrases_boost:[];
     if(Phrase&&boost.length&&'phrases' in instance){
       instance.phrases=boost
         .filter(p=>p&&typeof p.phrase==='string'&&p.phrase.trim())
         .map(p=>new Phrase(p.phrase,Number(p.poids)>0?Number(p.poids):5));
       dictationUsedPhrases=true;
     }
   }catch{
     // V14.30 : l'ajout des phrases a échoué immédiatement : instance propre
     // sans phrases, plutôt que de démarrer une instance à l'état incertain.
     dictationFallbackTried=true;
     return startRecognition(false);
   }
 }
 instance.onstart=()=>{
   if(recognition!==instance)return;
   recognizing=true;recordingButtons('recording');
   setStatus('#recordStatus','🎙️ Démarrage de la dictée…');
 };
 instance.onaudiostart=()=>{
   if(recognition!==instance)return;
   setStatus('#recordStatus','🎙️ Micro ouvert. Parle normalement, puis termine et enregistre.');
 };
 instance.onspeechstart=()=>{
   if(recognition!==instance)return;
   setStatus('#recordStatus','🎙️ Parole détectée…');
 };
 instance.onresult=event=>{
   if(recognition!==instance)return;
   // Rebuild from all current results, avoiding duplicate interim/final fragments.
   let final='',interim='';
   for(let i=0;i<event.results.length;i++){
     const r=event.results[i],t=r[0].transcript;
     if(r.isFinal)final+=t+' ';else interim+=t+' ';
   }
   liveFinal=final;liveInterim=interim;
   const preview=(dictationBaseFinal+' '+final+' '+interim).trim();
   $('#notes').value=(liveBefore.trim()+' '+preview).trim();
   setStatus('#recordStatus','🎙️ Texte reçu… Clique sur « Terminer et enregistrer » pour conserver cette séquence.');
 };
 instance.onerror=event=>{
   if(recognition!==instance)return;
   const code=event&&event.error?String(event.error):'unknown';
   if(code==='phrases-not-supported'&&dictationUsedPhrases&&!dictationFallbackTried&&!recordStopping){
     // V14.30 : repli unique sans lexique, déclenché à onend (le moteur
     // envoie toujours onend après onerror) pour ne pas démarrer une
     // deuxième reconnaissance par-dessus la première.
     dictationPendingFallback=true;
     setStatus('#recordStatus','🎙️ Lexique non pris en charge, nouvel essai sans lexique…');
     return;
   }
   if(code==='aborted'&&recordStopping)return; // arrêt manuel : pas une erreur
   dictationError=code;
   setStatus('#recordStatus',dictationErrorMessage(code));
 };
 instance.onend=()=>{
   if(recognition!==instance||instance._estimiaEnded)return;
   instance._estimiaEnded=true;
   if(dictationPendingFallback&&!recordStopping){
     dictationPendingFallback=false;dictationFallbackTried=true;
     // Conserver le texte déjà reconnu avant le repli, sans le dupliquer :
     // la nouvelle instance repart de zéro, on met l'acquis de côté.
     dictationBaseFinal=(dictationBaseFinal+' '+liveFinal+' '+liveInterim).trim();
     liveFinal='';liveInterim='';
     $('#notes').value=(liveBefore.trim()+' '+dictationBaseFinal).trim();
     setStatus('#recordStatus','🎙️ Démarrage de la dictée sans lexique…');
     startRecognition(false);
     return;
   }
   recognizing=false;recordStopping=false;
   // Remove live preview before appendTranscript, which adds the complete segment once.
   $('#notes').value=liveBefore;
   commitCurrentDictation();
 };
 recognizing=true;recordStopping=false;recordingButtons('recording');
 setStatus('#recordStatus','🎙️ Démarrage de la dictée…');
 try{instance.start()}catch(e){
   if(dictationUsedPhrases&&!dictationFallbackTried){
     dictationFallbackTried=true;
     dictationBaseFinal=(dictationBaseFinal+' '+liveFinal+' '+liveInterim).trim();
     liveFinal='';liveInterim='';
     startRecognition(false);
     return;
   }
   recognizing=false;recordStopping=false;
   $('#notes').value=liveBefore;
   const partial=(dictationBaseFinal+' '+liveFinal+' '+liveInterim).trim();
   if(partial){dictationError='start-failed';commitCurrentDictation();}
   else{
     dictationError=null;dictationUsedPhrases=false;dictationFallbackTried=false;dictationPendingFallback=false;dictationBaseFinal='';
     recordingButtons('ready');
     setStatus('#recordStatus','Impossible de démarrer : '+e.message);
   }
 }
}
function beginDictation(){
 if(recognizing||recordStopping)return;
 if(!SpeechRecognition){
   setStatus('#recordStatus',"Micro indisponible dans ce navigateur. Utilise Chrome ou le micro du clavier.");
   $('#notes').focus();return;
 }
 syncNotesToHistory();
 if(!dictationHistory.length&&$('#notes').value.trim()){
   dictationHistory=[{before:'',raw:$('#notes').value,cleaned:$('#notes').value,date:null,legacy:true}];
   persistDictations();renderHistory();
 }
 liveFinal='';liveInterim='';liveBefore=$('#notes').value;
 dictationError=null;dictationUsedPhrases=false;dictationFallbackTried=false;dictationPendingFallback=false;dictationBaseFinal='';
 startRecognition(true);
}
$('#record').addEventListener('click',beginDictation);
$('#newDictation')?.addEventListener('click',beginDictation);
$('#finishDictation')?.addEventListener('click',()=>{
 if(!recognition||recordStopping)return;
 recordStopping=true;setStatus('#recordStatus','⏳ Enregistrement de la séquence…');
 try{recognition.stop()}catch(e){recordStopping=false}
});
recordingButtons('idle');
$('#notes')?.addEventListener('input',()=>{if(!recognizing){syncNotesToHistory();recordingButtons('idle')}});


document.addEventListener('DOMContentLoaded',()=>{
  restoreDictations();recordingButtons('idle');
  const undo=$('#undoDictation'), clear=$('#clearDictation');
  if(undo) undo.addEventListener('click',()=>{
    if(recognizing){setStatus('#recordStatus','Termine la dictée en cours avant d’annuler.');return;} if(!dictationHistory.length){ setStatus('#recordStatus','Aucune dictée à annuler.'); return; }
    const last=dictationHistory.pop();
    $('#notes').value=last.before;
    renderHistory();persistDictations();$('#notes').dispatchEvent(new Event('input',{bubbles:true}));
    setStatus('#recordStatus','↩️ Dernière dictée annulée.');
  });
  if(clear) clear.addEventListener('click',()=>{
    if(recognizing){setStatus('#recordStatus','Termine la dictée en cours avant d’effacer.');return;} if(!$('#notes').value.trim()) return;
    if(confirm('Effacer toute la dictée ?')){
      $('#notes').value='';
      dictationHistory=[];
      renderHistory();persistDictations();$('#notes').dispatchEvent(new Event('input',{bubbles:true}));
      setStatus('#recordStatus','🗑️ Dictée effacée.');
    }
  });
});


const NUMWORDS_V6={
  'zéro':0,'zero':0,'un':1,'une':1,'deux':2,'trois':3,'quatre':4,'cinq':5,'six':6,
  'sept':7,'huit':8,'neuf':9,'dix':10,'onze':11,'douze':12,'treize':13,'quatorze':14,
  'quinze':15,'seize':16,'vingt':20,'trente':30,'quarante':40,'cinquante':50,'soixante':60
};
function lastMatch(text, rx){
  const flags=rx.flags.includes('g')?rx.flags:rx.flags+'g';
  const r=new RegExp(rx.source,flags); let out=null;
  for(const m of text.matchAll(r)) out=m;
  return out;
}
function numberToken(v){
  if(v==null) return null;
  const s=String(v).toLowerCase().trim();
  if(/^\d+(?:[.,]\d+)?$/.test(s)) return s.replace('.',',');
  return Object.prototype.hasOwnProperty.call(NUMWORDS_V6,s) ? String(NUMWORDS_V6[s]) : null;
}
function correctionAwareText(raw){
  let x=cleanDictation(raw);
  // Rewrite explicit correction sequences so the corrected value is closest to the noun.
  // "3 chambres pardon deux chambres" -> "deux chambres"
  x=x.replace(/(?:\d+|un|une|deux|trois|quatre|cinq|six|sept|huit|neuf)\s+chambres?\s+(?:pardon|non(?:\s+pardon)?|je corrige|correction|rectification|en fait)\s+(?:il y a\s+)?(\d+|un|une|deux|trois|quatre|cinq|six|sept|huit|neuf)(?:\s+chambres?)?/gi,'$1 chambres');
  x=x.replace(/terrasse\s+(?:de\s+)?(\d+(?:[.,]\d+)?)\s*m(?:2|²)[^.!?]{0,28}?(?:non(?:\s+je corrige)?|pardon|je corrige|correction|rectification)\s*(?:la terrasse\s+)?(?:fait\s+)?(\d+(?:[.,]\d+)?)\s*m(?:2|²)/gi,'terrasse $2 m²');
  x=x.replace(/(\d+(?:[.,]\d+)?)\s*m(?:2|²)\s+(?:pardon|non(?:\s+pardon)?|je corrige|correction|rectification)\s+(\d+(?:[.,]\d+)?)\s*m(?:2|²)/gi,'$2 m²');
  x=x.replace(/chauffage\s+(?:au |à l['’])?(gaz|électrique|electrique|fioul)[^.!?]{0,25}?(?:non|pardon|en fait|je corrige|correction)\s+(?:chauffage\s+)?(?:au |à l['’])?(gaz|électrique|electrique|fioul|pompe à chaleur|pac)/gi,'chauffage $2');
  return x;
}
function extractProfessional(raw){
  const t=normalizeFrenchNumbers(correctionAwareText(raw).toLowerCase());
  const p={};

  let m=lastMatch(t,/\b(\d+|un|une|deux|trois|quatre|cinq|six|sept|huit|neuf)\s+chambres?\b/gi);
  if(m) p['Chambres']=numberToken(m[1]);

  m=lastMatch(t,/\bterrasse(?:\s+de|\s+fait|\s+mesure)?\s*(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mètres?\s*carrés?)/gi);
  if(m) p['Terrasse']=m[1].replace('.',',')+' m²';

  const rooms=[];
  const roomRx=/\b(chambre\s*(?:\d+|un|une|deux|trois)?|séjour|sejour|salon|cuisine|bureau|cellier|buanderie|garage|terrasse|salle d['’ ]eau|salle de bains?)\s*(?:fait|mesure|de)?\s*(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mètres?\s*carrés?)/gi;
  for(const r of t.matchAll(roomRx)){
    const label=r[1].replace(/\s+/g,' ').trim();
    rooms.push(`${label} : ${r[2].replace('.',',')} m²`);
  }
  if(rooms.length) p['Surfaces par pièce']=[...new Set(rooms)].join(' · ');

  const verify=[];
  const checks=[
    ['Assainissement','assainissement'],['Toiture','toiture'],['Surface','surface'],
    ['Taxe foncière','taxe foncière'],['Urbanisme','urbanisme'],['Électricité','électricité|electricite']
  ];
  for(const [label,term] of checks){
    const rr=new RegExp(`(?:${term})[^.!?]{0,45}(?:pas v[ée]rifi[ée]|non v[ée]rifi[ée]|[àa] v[ée]rifier|je ne l['’ ]ai pas v[ée]rifi[ée]|je n['’ ]ai pas v[ée]rifi[ée]|je ne sais pas|inconnu)`,`i`);
    if(rr.test(t)) verify.push(label);
  }
  if(verify.length) p['À vérifier']=[...new Set(verify)].join(' · ');

  let view=[];
  if(/vue[^.!?]{0,45}d[ée]gag[ée]e/.test(t) || /belle vue d[ée]gag[ée]e/.test(t)) view.push('dégagée');
  if(/vue[^.!?]{0,55}montagnes?/.test(t) || (/\bvue\b/.test(t)&&/\bmontagnes?\b/.test(t))) view.push('sur les montagnes');
  if(/vue[^.!?]{0,45}mer\b/.test(t)) view.push('mer');
  if(/vue[^.!?]{0,45}panoramique/.test(t)) view.push('panoramique');
  if(view.length) p['Vue']=[...new Set(view)].join(' ');

  const source=[];
  if(/(?:le propriétaire|la propriétaire|le vendeur|la vendeuse)\s+(?:me dit|indique|précise|declare|déclare)/.test(t))
    source.push('Certaines informations proviennent d’une déclaration du propriétaire/vendeur');
  if(source.length) p['Provenance / prudence']=source.join(' · ');

  return p;
}
const WORDNUM = {
 'zéro':0,'zero':0,'un':1,'une':1,'deux':2,'trois':3,'quatre':4,'cinq':5,'six':6,'sept':7,'huit':8,'neuf':9,'dix':10,
 'onze':11,'douze':12,'treize':13,'quatorze':14,'quinze':15,'seize':16,'vingt':20,'trente':30,'quarante':40,
 'cinquante':50,'soixante':60
};
// V14.20 : parseur de nombres français composés. L'ancien remplacement mot à
// mot détruisait les valeurs (« trente-huit » -> « 30 8 » lu 30,8 ;
// « quatre-vingt-dix-sept » -> « 4 20 10 7 »). Chaque séquence maximale de
// mots-nombres est évaluée d'un bloc ; une séquence invalide est laissée
// telle quelle plutôt que transformée en valeur fausse.
// V14.23 (B06) : parseur strict, aligné mot pour mot avec
// frenchSurfaceWordsToNumber de v13_visite.js. Séquence ambiguë ou
// invalide (« vingt trente », « douze dix ») -> null, texte conservé,
// aucune valeur inventée.
function parseFrenchNumberWords(words){
  const w=words.filter(x=>x!=='et');
  if(!w.length||w.some(x=>WORDNUM[x]==null&&x!=='cent'&&x!=='cents'&&x!=='mille'&&x!=='vingts'))return null;
  const unit=x=>WORDNUM[x]!=null&&WORDNUM[x]<10?WORDNUM[x]:null;
  const under100=t=>{
    if(!t.length)return 0;
    if(t[0]==='quatre'&&(t[1]==='vingt'||t[1]==='vingts')){
      const r=t.slice(2);
      if(!r.length)return 80;
      if(r[0]==='dix'){if(r.length===1)return 90;const u=unit(r[1]);return r.length===2&&u>=7?90+u:null;}
      if(r.length===1&&WORDNUM[r[0]]>=11&&WORDNUM[r[0]]<=16)return 80+WORDNUM[r[0]];
      const u=unit(r[0]);return r.length===1&&u>0?80+u:null;
    }
    if(t[0]==='soixante'){
      const r=t.slice(1);
      if(!r.length)return 60;
      if(r[0]==='dix'){if(r.length===1)return 70;const u=unit(r[1]);return r.length===2&&u>=7?70+u:null;}
      if(r.length===1&&WORDNUM[r[0]]>=11&&WORDNUM[r[0]]<=16)return 60+WORDNUM[r[0]];
      const u=unit(r[0]);return r.length===1&&u>0?60+u:null;
    }
    if(WORDNUM[t[0]]>=20&&WORDNUM[t[0]]<=50){
      if(t.length===1)return WORDNUM[t[0]];
      const u=unit(t[1]);return t.length===2&&u>0?WORDNUM[t[0]]+u:null;
    }
    if(t[0]==='dix'){
      if(t.length===1)return 10;
      const u=unit(t[1]);return t.length===2&&u>=7?10+u:null;
    }
    if(t.length===1&&WORDNUM[t[0]]!=null)return WORDNUM[t[0]];
    return null;
  };
  const under1000=t=>{
    const ci=t.findIndex(x=>x==='cent'||x==='cents');
    if(ci<0)return under100(t);
    if(t.some((x,i)=>i>ci&&(x==='cent'||x==='cents')))return null;
    const mult=ci===0?1:(ci===1&&unit(t[0])>=1?unit(t[0]):null);
    if(mult==null)return null;
    const rest=under100(t.slice(ci+1));
    return rest==null?null:mult*100+rest;
  };
  const mi=w.indexOf('mille');
  if(mi<0)return under1000(w);
  if(w.some((x,i)=>i>mi&&x==='mille'))return null;
  const before=mi===0?1:under1000(w.slice(0,mi));
  const after=w.length>mi+1?under1000(w.slice(mi+1)):0;
  if(before==null||before<=0||after==null)return null;
  return before*1000+after;
}
function normalizeFrenchNumbers(text){
  let out=' '+String(text||'').toLowerCase().replace(/[’']/g,"'")+' ';
  const word='(?:zéro|zero|un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze|treize|quatorze|quinze|seize|vingt|vingts|trente|quarante|cinquante|soixante|cents?|mille)';
  const seq=new RegExp(`\\b${word}(?:[ -]+(?:et[ -]+)?${word})*\\b`,'g');
  // V14.23 (N09) : « douze virgule zéro cinq » = 12,05 (zéro initial conservé).
  out=out.replace(new RegExp(`\\b(${word}(?:[ -]+(?:et[ -]+)?${word})*)\\s+virgule\\s+(${word}(?:[ -]+(?:et[ -]+)?${word})*)\\b`,'g'),(m,intWords,decWords)=>{
    const intPart=parseFrenchNumberWords(intWords.split(/[ -]+/));if(intPart==null)return m;
    const decTokens=decWords.split(/[ -]+/).filter(x=>x&&x!=='et');
    const DIGITS={'zéro':'0','zero':'0','un':'1','une':'1','deux':'2','trois':'3','quatre':'4','cinq':'5','six':'6','sept':'7','huit':'8','neuf':'9'};
    let dec=null;
    if(decTokens.every(x=>DIGITS[x]!=null))dec=decTokens.map(x=>DIGITS[x]).join('');
    else{const v=parseFrenchNumberWords(decTokens);if(v!=null)dec=String(v).padStart(2,'0');}
    return dec==null?m:intPart+','+dec;
  });
  out=out.replace(seq,match=>{
    // « douze et onze » = deux surfaces distinctes, pas 23 : seul
    // « soixante et onze / et un » après une dizaine forme un composé.
    const parts=match.split(/\s+et\s+/);
    if(parts.length>1&&!/^(?:soixante|vingt|trente|quarante|cinquante)$/.test(parts[0].split(/[ -]+/).at(-1))){
      return parts.map(p=>{const v=parseFrenchNumberWords(p.split(/[ -]+/));return v==null?p:String(v)}).join(' et ');
    }
    const value=parseFrenchNumberWords(match.split(/[ -]+/));
    return value==null?match:String(value);
  });
  // Séparateurs de milliers dictés : « 1 200 m² », « 1 450 euros ».
  for(let i=0;i<3;i++)out=out.replace(/\b(\d{1,3})[\s\u00a0\u202f](\d{3})(?=\s*(?:m²|m2|mètres?\s*carrés?|euros?|€))/g,'$1$2');
  // "48 50 m²" => "48,50 m²" (common speech-recognition rendering of decimals)
  out=out.replace(/\b(\d{1,4})\s+(\d{1,2})\s*(m(?:2|²)|mètres?\s*carrés?)/g,'$1,$2 $3');
  return out.trim();
}
function extractNumber(text, patterns){
  for(const p of patterns){
    const m=text.match(p);
    if(m) return m[1].replace(',','.');
  }
  return null;
}
function yesNo(text, yesPatterns, noPatterns=[]){
  if(noPatterns.some(p=>p.test(text))) return 'Non';
  if(yesPatterns.some(p=>p.test(text))) return 'Oui';
  return null;
}
function localStructure(){
  const raw=$('#notes').value.trim();
  const t=normalizeFrenchNumbers(raw);
  const facts={};
  const address=$('#address').value.trim(), type=$('#type').value.trim(), surfaceField=($('#surface')?.value||$('#surfaceHab')?.value||'').trim();
  if(address) facts['Adresse']=address;
  if(type) facts['Type']=type;

  let surface=surfaceField || extractNumber(t,[
    /(?:surface(?:\s+habitable|\s+carrez)?|loi carrez)[^0-9]{0,20}(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mètres?\s*carrés?)/,
    /(?:appartement|maison|villa|studio)[^0-9]{0,25}(?:de|d'environ|environ)?\s*(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mètres?\s*carrés?)/,
    /\b(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mètres?\s*carrés?)\b/
  ]);
  if(surface) facts['Surface habitable / Carrez']=String(surface).replace('.',',')+' m²';

  const rooms=extractNumber(t,[/\b(\d+)\s*pi[eè]ces?\b/,/\bt\s*(\d+)\b/]);
  const bedrooms=extractNumber(t,[/\b(\d+)\s*chambres?\b/]);
  const levels=extractNumber(t,[/\b(?:sur|avec)\s*(\d+)\s*niveaux?\b/,/\b(\d+)\s*niveaux?\b/]);
  const land=extractNumber(t,[/(?:terrain|parcelle)[^0-9]{0,20}(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mètres?\s*carrés?)/]);
  const terrace=extractNumber(t,[/terrasse[^0-9]{0,20}(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mètres?\s*carrés?)/]);
  const balcony=extractNumber(t,[/balcon[^0-9]{0,20}(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mètres?\s*carrés?)/]);
  const garage=extractNumber(t,[/garage[^0-9]{0,20}(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mètres?\s*carrés?)/]);
  const cellar=extractNumber(t,[/(?:cave|cellier)[^0-9]{0,20}(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mètres?\s*carrés?)/]);
  const parking=extractNumber(t,[/\b(\d+)\s*(?:places?|stationnements?)\b/]);
  const dpe=(t.match(/\bdpe\s*(?:est|class[ée]|:|-)?\s*([a-g])\b/)||[])[1];

  if(rooms) facts['Pièces']=rooms;
  if(bedrooms) facts['Chambres']=bedrooms;
  if(levels) facts['Niveaux']=levels;
  if(land) facts['Terrain']=land.replace('.',',')+' m²';
  if(terrace) facts['Terrasse']=terrace.replace('.',',')+' m²';
  if(balcony) facts['Balcon']=balcony.replace('.',',')+' m²';
  if(garage) facts['Garage']=garage.replace('.',',')+' m²';
  if(cellar) facts['Cave / cellier']=cellar.replace('.',',')+' m²';
  if(parking) facts['Stationnement']=parking+' place(s)';
  else if(/\bparking\b|\bstationnement\b/.test(t)) facts['Stationnement']='Mentionné';
  if(dpe) facts['DPE']=dpe.toUpperCase();

  // Exposure only when explicitly attached to an orientation concept; avoids "la vue est belle" => EST.
  const expPatterns=[
    [/(?:expos[ée]|exposition|orient[ée]|orientation)\s+(?:plein\s+)?sud[\s-]?est\b/,'SUD-EST'],
    [/(?:expos[ée]|exposition|orient[ée]|orientation)\s+(?:plein\s+)?sud[\s-]?ouest\b/,'SUD-OUEST'],
    [/(?:expos[ée]|exposition|orient[ée]|orientation)\s+nord[\s-]?est\b/,'NORD-EST'],
    [/(?:expos[ée]|exposition|orient[ée]|orientation)\s+nord[\s-]?ouest\b/,'NORD-OUEST'],
    [/(?:expos[ée]|exposition|orient[ée]|orientation)\s+(?:plein\s+)?sud\b/,'SUD'],
    [/(?:expos[ée]|exposition|orient[ée]|orientation)\s+(?:plein\s+)?ouest\b/,'OUEST'],
    [/(?:expos[ée]|exposition|orient[ée]|orientation)\s+(?:plein\s+)?est\b/,'EST'],
    [/(?:expos[ée]|exposition|orient[ée]|orientation)\s+(?:plein\s+)?nord\b/,'NORD']
  ];
  const ep=expPatterns.find(([r])=>r.test(t)); if(ep) facts['Exposition']=ep[1];

  const heating=[];
  if(/chauffage[^.]{0,45}[ée]lectrique|radiateurs?\s+[ée]lectriques?/.test(t)) heating.push('Électrique');
  if(/pompe [àa] chaleur|\bpac\b/.test(t)) heating.push('Pompe à chaleur');
  if(/chauffage[^.]{0,30}gaz|chaudi[eè]re[^.]{0,20}gaz/.test(t)) heating.push('Gaz');
  if(/\bfioul\b/.test(t)) heating.push('Fioul');
  if(/\bpo[eê]le\b/.test(t)) heating.push('Poêle');
  if(heating.length) facts['Chauffage']=[...new Set(heating)].join(' + ');

  const dg=yesNo(t,[/double vitrage/],[/simple vitrage/]); if(dg) facts['Double vitrage']=dg;
  const ac=yesNo(t,[/climatisation|\bclim\b/],[/pas de climatisation|pas de clim\b|sans climatisation|sans clim\b/]); if(ac) facts['Climatisation']=ac;
  const pool=yesNo(t,[/\bpiscine\b/],[/pas de piscine|sans piscine/]); if(pool) facts['Piscine']=pool;
  const elevator=yesNo(t,[/ascenseur/],[/sans ascenseur|pas d'ascenseur/]); if(elevator) facts['Ascenseur']=elevator;

  const states=[
    [/tr[eè]s bon [ée]tat|excellent [ée]tat/,'Très bon état'],
    [/bon [ée]tat/,'Bon état'],
    [/rafra[iî]chissement|[àa] rafra[iî]chir/,'Rafraîchissement à prévoir'],
    [/gros travaux|[àa] r[ée]nover|r[ée]novation compl[eè]te/,'Rénovation importante à prévoir'],
    [/\btravaux\b|\br[ée]novation\b/,'Travaux à prévoir']
  ];
  const st=states.find(([r])=>r.test(t)); if(st) facts['État']=st[1];

  const features=[];
  if(/\bvue\b/.test(t)) features.push('Vue mentionnée');
  if(/vue[^.]{0,30}(belle|d[ée]gag[ée]e|panoramique|mer|montagne)/.test(t)) features.push('Vue valorisante à vérifier');
  if(/plain[- ]pied/.test(t)) features.push('Plain-pied mentionné');
  if(/volets? roulants?/.test(t)) features.push('Volets roulants');
  if(/persiennes?/.test(t)) features.push('Persiennes');
  if(/\bfibre\b/.test(t)) features.push('Fibre');
  if(/\bjardin\b/.test(t)) features.push('Jardin');
  if(/\bcour\b/.test(t)) features.push('Cour');
  if(/\bchemin[ée]e\b/.test(t)) features.push('Cheminée');
  if(features.length) facts['Éléments relevés']=[...new Set(features)].join(' · ');


  // --- Fiche immobilière enrichie V4 ---
  const floor=extractNumber(t,[/(?:au|situ[ée] au|appartement au)\s*(\d+)(?:er|e|ème)?\s*[ée]tage/,/(\d+)(?:er|e|ème)?\s*[ée]tage/]);
  if(floor) facts['Étage']=floor;
  if(/\brez[- ]de[- ]chauss[ée]e\b|\brdc\b/.test(t)) facts['Étage']='Rez-de-chaussée';

  const year=extractNumber(t,[/(?:construit|construction|ann[ée]e de construction)[^0-9]{0,20}((?:18|19|20)\d{2})/]);
  if(year) facts['Année de construction']=year;

  const charges=extractNumber(t,[/(?:charges?(?: de copropri[ée]t[ée])?)[^0-9]{0,20}(\d+(?:[.,]\d+)?)\s*(?:€|euros?)/]);
  if(charges) facts['Charges']=charges.replace('.',',')+' € (périodicité à vérifier)';
  const tax=extractNumber(t,[/(?:taxe fonci[eè]re)[^0-9]{0,20}(\d+(?:[.,]\d+)?)\s*(?:€|euros?)/]);
  if(tax) facts['Taxe foncière']=tax.replace('.',',')+' €';

  if(/\bcopropri[ée]t[ée]\b/.test(t)) facts['Copropriété']='Oui / mentionnée';
  if(/pas de copropri[ée]t[ée]|hors copropri[ée]t[ée]/.test(t)) facts['Copropriété']='Non';

  const kitchen=[];
  if(/cuisine[^.]{0,30}ouverte|cuisine am[ée]ricaine/.test(t)) kitchen.push('Ouverte');
  if(/cuisine[^.]{0,30}s[ée]par[ée]e/.test(t)) kitchen.push('Séparée');
  if(/cuisine[^.]{0,30}[ée]quip[ée]e/.test(t)) kitchen.push('Équipée');
  if(/cuisine[^.]{0,30}am[ée]nag[ée]e/.test(t)) kitchen.push('Aménagée');
  if(kitchen.length) facts['Cuisine']=[...new Set(kitchen)].join(' · ');

  const bath=[];
  if(/salle de bains?/.test(t)) bath.push('Salle de bains');
  if(/salle d[' ]eau/.test(t)) bath.push("Salle d’eau");
  if(/douche [àa] l[' ]italienne/.test(t)) bath.push("Douche à l’italienne");
  if(/baignoire/.test(t)) bath.push('Baignoire');
  if(bath.length) facts['Sanitaires']=[...new Set(bath)].join(' · ');
  if(/wc[^.]{0,20}s[ée]par[ée]|toilettes?[^.]{0,20}s[ée]par[ée]/.test(t)) facts['WC']='Séparé(s)';

  const shutters=[];
  if(/volets? roulants?[^.]{0,20}[ée]lectriques?/.test(t)) shutters.push('Volets roulants électriques');
  else if(/volets? roulants?/.test(t)) shutters.push('Volets roulants');
  if(/persiennes?/.test(t)) shutters.push('Persiennes');
  if(/volets? bois/.test(t)) shutters.push('Volets bois');
  if(shutters.length) facts['Fermetures']=[...new Set(shutters)].join(' · ');

  const defects=[];
  if(/bruit|bruyant|nuisance sonore/.test(t)) defects.push('Nuisance sonore mentionnée');
  if(/vis[- ]?[àa][- ]?vis/.test(t)) defects.push('Vis-à-vis mentionné');
  if(/humidit[ée]/.test(t)) defects.push('Humidité mentionnée');
  if(/fissure/.test(t)) defects.push('Fissure(s) mentionnée(s)');
  if(/toiture[^.]{0,30}[àa] refaire|toit[^.]{0,30}[àa] refaire/.test(t)) defects.push('Toiture à reprendre');
  if(/electricit[ée][^.]{0,30}[àa] refaire/.test(t)) defects.push('Électricité à reprendre');
  if(defects.length) facts['Points de vigilance']=defects.join(' · ');

  const positives=[];
  if(/lumineux|lumineuse|tr[eè]s clair/.test(t)) positives.push('Lumineux');
  if(/calme/.test(t)) positives.push('Calme');
  if(/sans vis[- ]?[àa][- ]?vis/.test(t)) positives.push('Sans vis-à-vis');
  if(/vue[^.]{0,40}panoramique/.test(t)) positives.push('Vue panoramique');
  else if(/vue[^.]{0,40}d[ée]gag[ée]e/.test(t)) positives.push('Vue dégagée');
  else if(/belle vue|vue[^.]{0,30}belle/.test(t)) positives.push('Belle vue');
  if(/montagne/.test(t) && /\bvue\b/.test(t)) positives.push('Vue montagne');
  if(/mer/.test(t) && /\bvue\b/.test(t)) positives.push('Vue mer');
  if(positives.length) facts['Atouts']=[...new Set(positives)].join(' · ');

  const diagnostics=[];
  if(/diagnostics?[^.]{0,30}(?:sans anomalie|aucun probl[eè]me|ras)/.test(t)) diagnostics.push('Pas d’anomalie signalée dans la dictée');
  if(/amiante/.test(t)) diagnostics.push('Amiante mentionné');
  if(/plomb/.test(t)) diagnostics.push('Plomb mentionné');
  if(/termites?/.test(t)) diagnostics.push('Termites mentionnées');
  if(diagnostics.length) facts['Diagnostics – notes agent']=diagnostics.join(' · ');

  const pro=extractProfessional(raw+' '+correction);
  Object.assign(facts,pro);
  facts['Notes de visite']=raw;
  return facts;
}

$('#analyse').addEventListener('click',()=>{
  if(window.estimiaV13Active)return;
  const notes=$('#notes').value.trim();
  if(!notes){setStatus('#recordStatus','Dicte ou écris d’abord tes notes.');return}
  renderFacts(localStructure());
  setStatus('#recordStatus','✓ Fiche préparée gratuitement à partir de tes notes. Vérifie les informations.');
});

function renderFacts(j){
  const entries=Object.entries(j).filter(([k,v])=>v!==null&&v!==''&&!(Array.isArray(v)&&!v.length));
  $('#facts').innerHTML=entries.length?entries.map(([k,v])=>`<div class="fact"><span>${esc(k)}</span><strong>${esc(Array.isArray(v)?v.join(' · '):typeof v==='object'?JSON.stringify(v):v)}</strong></div>`).join(''):'<div class="empty">Aucune information structurée.</div>';
}

// V14.06 : sauvegarde locale gérée exclusivement par v13_dossiers_pro.js.


$('#new').addEventListener('click',()=>{if(confirm('Créer un nouveau dossier ?'))location.reload()});
