(function(){
const q=s=>document.querySelector(s);
const fmt=n=>Number(n).toLocaleString('fr-FR',{style:'currency',currency:'EUR',maximumFractionDigits:0});
// V14.29 : arrondi au millier, demi-millier supérieur. Math.round(90000*1.15/1000)
// donnait 103 (103499,999… en virgule flottante) au lieu de 104.
const round1000=n=>Math.floor(n/1000+0.5+1e-9)*1000;
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const transactionDataset='https://www.data.gouv.fr/datasets/demandes-de-valeurs-foncieres-geolocalisees';
window.estimiaTransactionSourceUrl=value=>{
 try{const u=new URL(String(value||''));if(!['https:','http:'].includes(u.protocol))return '';if(u.hostname==='files.data.gouv.fr'&&u.pathname.startsWith('/geo-dvf/'))return transactionDataset;return u.href;}catch{return '';}
};
function repairTransactionLinks(){document.querySelectorAll('#estimationResults a[href]').forEach(a=>{const fixed=window.estimiaTransactionSourceUrl(a.getAttribute('href'));if(fixed)a.href=fixed;});}
document.addEventListener('estimia:estimation-restored',repairTransactionLinks);
const btn=q('#launchEstimation');if(!btn)return;

const qualityIds=['#unitAdjustmentsJSON','#estCondition','#estPlannedWorks','#estValueWorks','#estQualityMode','#estQualityRate','#estWorkBudget','#estOtherAdjustment','#estQualityReason','#notes','#correction'];
function qualityConfig(){
 let mode=q('#estQualityMode')?.value||'etat',budgetText=q('#estWorkBudget')?.value||'';
 const notes=String(q('#notes')?.value||'')+' '+String(q('#correction')?.value||'');
 const spoken=[...notes.matchAll(/\bbudget\s+(?:net\s+)?(?:de\s+|des\s+)?travaux\s*(?:de|:|est de|estim[ée] [àa])?\s*(\d[\d ]*(?:[.,]\d+)?)\s*(?:euros?|€)/gi)].at(-1);
 if(mode!=='aucun'&&spoken&&(!budgetText||budgetText===q('#estWorkBudget')?.dataset.dictationValue)){budgetText=spoken[1].replace(/ /g,'').replace(',','.');q('#estWorkBudget').value=budgetText;q('#estWorkBudget').dataset.dictationValue=budgetText;q('#estQualityMode').value=mode='budget';}
 const condition=q('#estCondition')?.value||'',rateText=q('#estQualityRate')?.value||'',reason=q('#estQualityReason')?.value.trim()||'';
 const defaultRate=/réhabiliter/i.test(condition)?-25:/rénover/i.test(condition)?-15:/rafraîchir/i.test(condition)?-5:0;
 const rate=rateText===''?defaultRate:Number(rateText),budget=Number(budgetText),other=Number(q('#estOtherAdjustment')?.value||0);
 if(!Number.isFinite(rate)||rate< -80||rate>30||!Number.isFinite(budget)||budget<0||!Number.isFinite(other))throw Error('Ajustements invalides : vérifier le taux et les montants saisis');
 if(mode==='budget'&&budgetText==='')throw Error('Renseignez le budget net de travaux à déduire ou choisissez la méthode par état');
 const needsReason=((mode==='etat'&&rateText!==''&&rate!==defaultRate)||other!==0)&&!reason;
 const unitStates={};if(q('#estCondition')?.dataset.qualityManual!=='true'&&rateText==='')for(const s of window.estimiaConditionSignals?.(notes)||[])if(s.type)unitStates[s.key||s.type]=s.condition;
 let essential={};try{essential=JSON.parse(q('#essentialDataJSON')?.value||'{}')}catch{}
 for(const [key,state]of Object.entries(essential.units||{}))if(state.manual?.condition&&rateText===''){const chosen=state.answers?.condition?.[0]||'';if(key==='principal'){/* Le champ global est synchronisé par le sélecteur. */}else unitStates[key]=chosen;}
 let perUnit={};try{perUnit=JSON.parse(q('#unitAdjustmentsJSON')?.value||'{}')}catch{}if(Object.values(perUnit).some(v=>v.method==='budget')&&JSON.parse(q('#propertyUnitsJSON')?.value||'[]').length<2)throw Error('Retirez les anciens budgets par logement : plusieurs logements identifiés sont nécessaires');
 return {mode,condition,rate,budget,other,reason:needsReason?'Ajustement saisi par l’utilisateur — justification à compléter':reason,unitStates,works:q('#estPlannedWorks')?.value||''};
}
function unitBudgetQuality(d,c){
 let settings={};try{settings=JSON.parse(q('#unitAdjustmentsJSON')?.value||'{}')}catch{throw Error('Ajustements par logement illisibles');}
 const active=Object.entries(settings).filter(([k,v])=>v.method==='budget');if(!active.length)return null;
 if(!d.unitBases?.length||d.unitBases.length<2)throw Error('Les budgets par logement nécessitent plusieurs logements identifiés ; retirez les anciens budgets si le bien a changé');
 if(c.mode!=='etat')throw Error('Les budgets par logement remplacent l’état du logement concerné. Choisissez la méthode par état pour les autres logements, sans budget global ni méthode sans correction');
 for(const[k,v]of active){if(!d.unitBases.some(x=>(x.unit.key||x.unit.label)===k))throw Error('Un budget concerne un logement retiré : vérifiez les ajustements par logement');if(!Number.isFinite(Number(v.budget))||v.budget===''||Number(v.budget)<0||!String(v.reason||'').trim())throw Error('Budget par logement : montant positif ou nul et justification requis');}
 const components=[],notes=[],sums={centrale:0,basse:0,haute:0};
 for(const x of d.unitBases){const key=x.unit.key||x.unit.label,v=settings[key],budget=v?.method==='budget'?Number(v.budget):null,state=c.unitStates[key]||c.unitStates[key.split(' ')[0]],rate=budget!==null?0:state?(/réhabiliter/.test(state)?-25:/rénover/.test(state)?-15:/rafraîchir/.test(state)?-5:0):c.rate;for(const k of Object.keys(sums)){const amount=Number(x.value[k])*(1+rate/100)-(budget||0);if(amount<=0)throw Error('Travaux supérieurs à la valeur disponible pour '+x.unit.label);sums[k]+=amount;}const delta=budget!==null?-budget:Number(x.value.centrale)*rate/100;components.push([x.unit.label+' — '+(budget!==null?'budget net remplaçant l’état ; '+v.reason:'correction d’état '+rate+' %'),delta]);notes.push(x.unit.label+' : '+(budget!==null?fmt(budget)+' de travaux nets, sans décote d’état supplémentaire. '+v.reason:rate+' % selon l’état'))}
 if(c.other)components.push(['Autre ajustement déclaré',c.other]);for(const k of Object.keys(sums)){sums[k]=round1000(sums[k]+c.other);if(sums[k]<=0)throw Error('Les corrections dépassent la valeur disponible');}const before=Number(d.centrale)+components.reduce((a,r)=>a+r[1],0);if(sums.centrale!==before)components.push(['Arrondi de la valeur centrale',sums.centrale-before]);const note=notes.join(' ; ')+(c.reason?' ; '+c.reason:'')+'. Hypothèses à vérifier sur les comparables et les devis.';return {...d,...sums,qualityComponents:components,qualityChanged:true,qualityNote:note,avertissement:(d.avertissement||'')+' '+note};
}
function adjustQuality(d,c){
 const byUnit=d.unitBases?.length?unitBudgetQuality(d,c):null;if(byUnit)return byUnit;
 const factor=c.mode==='etat'?1+c.rate/100:1,cost=c.mode==='budget'?c.budget:0;
 const scoped=c.mode==='etat'&&d.unitBases?.length>1&&Object.keys(c.unitStates).length>0;
 const rateFor=u=>{const state=c.unitStates[u.key]||c.unitStates[u.key.split(' ')[0]]||'';return /réhabiliter/.test(state)?-25:/rénover/.test(state)?-15:/rafraîchir/.test(state)?-5:0;};
 const calc=(value,key)=>round1000((scoped?d.unitBases.reduce((v,x)=>v+Number(x.value[key])*(1+rateFor(x.unit)/100),0):Number(value)*factor)-cost+c.other);
 const values={centrale:calc(d.centrale,'centrale'),basse:calc(d.basse,'basse'),haute:calc(d.haute,'haute')};
 if(Object.values(values).some(x=>!Number.isFinite(x)||x<=0))throw Error('Les corrections dépassent la valeur disponible. Revoyez les comparables et les travaux ; aucun montant nul ou négatif n’est retenu');
 // Preserve exact DVF values when there is no correction.
 const changed=(scoped?d.unitBases.some(x=>rateFor(x.unit)!==0):factor!==1)||cost!==0||c.other!==0;
 const formula=scoped?'hypothèses internes provisoires par logement, non issues d’un barème officiel : '+d.unitBases.map(x=>x.unit.label+' '+(c.unitStates[x.unit.key]||c.unitStates[x.unit.key.split(' ')[0]]||'état non précisé')+' '+rateFor(x.unit)+' %').join(' ; '):c.mode==='budget'?'budget net de travaux déduit : '+fmt(cost)+' ; aucune décote d’état ajoutée':c.mode==='aucun'?'comparables déclarés de même état : aucune correction d’état':'état '+(c.condition||'non précisé')+' : '+(c.rate>0?'+':'')+c.rate+' % (hypothèse interne, non issue d’un barème officiel)';
 const note='Base DVF avant correction : '+fmt(d.centrale)+'. Calcul en l’état : '+formula+(c.other?' ; autres ajustements '+fmt(c.other):'')+'.'+(c.reason?' Justification : '+c.reason+'.':'')+(c.works?' Travaux déclarés : '+c.works+'.':'')+' L’état des ventes DVF n’est pas documenté ; vérifier que la correction n’est pas déjà reflétée par les comparables. Aucun DPE présumé.';
 const components=[];
 if(scoped){for(const x of d.unitBases){const rate=rateFor(x.unit);components.push([x.unit.label+' — base '+fmt(x.value.centrale)+' ; état '+rate+' %',Number(x.value.centrale)*rate/100]);}}
 else if(c.mode==='etat'&&c.rate)components.push(['Votre bien — correction d’état '+c.rate+' %',Number(d.centrale)*c.rate/100]);
 if(cost)components.push(['Budget net de travaux (remplace la décote d’état)',-cost]);
 if(c.other)components.push(['Autre ajustement déclaré',c.other]);
 const beforeRound=Number(d.centrale)+components.reduce((a,x)=>a+x[1],0),final=changed?values.centrale:Number(d.centrale),rounding=Math.round((final-beforeRound)*100)/100;
 if(rounding)components.push(['Arrondi de la valeur centrale',rounding]);
 return {...d,qualityComponents:components,...(changed?values:{}),avertissement:(d.avertissement||'')+' '+note,qualityNote:note,qualityChanged:changed};
}
let estimateTask=null,estimateTaskEpoch=-1,qualityTimer=null,qualityTimerEpoch=null,pendingQualityEpoch=null;
// V14.27 (F01/F02) : calculs programmés en file derrière celui d'un autre
// dossier, comptés par jeton de dossier ; ils comptent comme calcul du
// dossier courant pour l'état du bouton et le blocage des validations.
const queuedEstimateEpochs=new Map();
// V14.27 (F01) : l'état du bouton de calcul ne dépend que des calculs du
// dossier courant (en cours ou programmé) ; un calcul d'un autre dossier
// ne le désactive jamais, et il est recalculé à chaque ouverture de
// dossier et à chaque fin de calcul.
function refreshEstimateButton(){btn.disabled=(!!estimateTask&&estimateTaskEpoch===dvfCaseEpoch)||queuedEstimateEpochs.has(dvfCaseEpoch);}
// V14.27 (F02) : un calcul du dossier courant programmé, en attente
// (pendingQuality/minuteur qualité) ou en cours interdit toute validation
// de montant, avis manuel comme modification justifiée.
function currentCalculationBusy(){const result=q('#estimationResults');const persistedStale=result?.dataset.calculationPending==='true'&&result.dataset.manualEstimate!=='true'&&!!result.querySelector('.estimationValueAmount');return persistedStale||(!!estimateTask&&estimateTaskEpoch===dvfCaseEpoch)||pendingQualityEpoch===dvfCaseEpoch||qualityTimerEpoch===dvfCaseEpoch||queuedEstimateEpochs.has(dvfCaseEpoch);}
// V14.25 (D01) : jeton d'identité de dossier — incrémenté à chaque
// ouverture de dossier ; toute réponse DVF reçue avec un jeton périmé
// est ignorée sans toucher au dossier ouvert entre-temps.
let dvfCaseEpoch=0;
// V14.26 (E03) : à l'ouverture d'un autre dossier, tout ajustement qualité
// en attente et tout minuteur du dossier précédent sont abandonnés : ils ne
// doivent jamais être consommés dans le dossier nouvellement ouvert.
document.addEventListener('estimia:case-ready',()=>{dvfCaseEpoch++;pendingQualityEpoch=null;clearTimeout(qualityTimer);qualityTimerEpoch=null;refreshEstimateButton();reconcileRestoredEstimate();});
// V14.28 (G01) : réconcilier à la restauration un brouillon sauvegardé
// « à actualiser » (ajustement modifié, recalcul non terminé). L'ordre de
// restauration (estimation-restored puis case-ready) annulait le minuteur
// programmé avant l'incrément du jeton : le recalcul ne reprenait jamais,
// mais l'indicateur persisté subsistait et la validation l'oubliait.
// Ici, après l'incrément : avis manuel ou refus DVF sans montant
// statistique = indicateur levé, avis de secours préservé et validable ;
// résultat statistique périmé = recalcul repris automatiquement, et
// currentCalculationBusy() refuse toute validation jusqu'à sa fin.
function reconcileRestoredEstimate(){
 const result=q('#estimationResults');
 if(!result||result.dataset.calculationPending!=='true')return;
 if(result.dataset.manualEstimate==='true'||!result.querySelector('.estimationValueAmount')){result.dataset.calculationPending='false';return;}
 q('#estimationStatus').textContent='Brouillon rouvert avec un calcul à actualiser : recalcul repris automatiquement, validation possible après son résultat.';
 scheduleQuality();
}
// V14.24 (C03/C04) : aucune restauration HTML globale entre dossiers.
// Invalider une proposition = retirer seulement son bloc du dossier
// courant ; l'avis manuel affiché n'est jamais remplacé par un autre.
function invalidateDvfProposal(message){
 const result=q('#estimationResults');if(!result?.dataset.dvfProposal)return false;
 delete result.dataset.dvfProposal;result.querySelector('.dvfProposal')?.remove();
 if(message)q('#estimationStatus').textContent=message;
 return true;
}
// V14.23 (B08) : après passage manuel, aucune ancienne référence DVF
// (marketEvidence) ne reste affichée ni exportée.
function clearMarketEvidence(){try{window.estimiaRenderMarketEvidence?.();}catch{}const host=q('#marketEvidence');if(host&&q('#estimationResults')?.dataset.manualEstimate==='true')host.innerHTML='';}
// V14.23 (B07) : rendu statistique factorisé, utilisé soit directement,
// soit après choix explicite de Damien d'accepter une proposition DVF
// arrivée après un avis manuel (jamais d'écrasement automatique).
function applyStatisticalResult(d,quality,units,rawDvf,rawBase){
 const status=q('#estimationStatus'),result=q('#estimationResults');
 // V14.24 (C01) : dataset.dvfBase ne contient que la réponse DVF brute
 // avant ajustement qualité (y compris unitBases multi-logements) ;
 // tout recalcul repart de cette base, jamais du résultat ajusté.
 result.dataset.dvfBase=JSON.stringify(rawBase||d);result.dataset.dvfInputKey=geometryKey();
 q('#qualityAdjustmentStatus').textContent=d.qualityNote;
 delete result.dataset.manualEstimate;delete result.dataset.dvfRefusal;delete result.dataset.dvfProposal;delete result.dataset.manualStale;delete result.dataset.manualInvalidated;
 result.dataset.unitValuation=String(units.length>1);result.dataset.dvfMedian=String(d.prix_m2_median||'');result.dataset.dvfCount=String(d.nombre||'');result.dataset.periodStart=d.periode_debut||'';result.dataset.periodEnd=d.periode_fin||'';result.dataset.originalEstimate=JSON.stringify({centrale:d.centrale,basse:d.basse,haute:d.haute,qualityComponents:d.qualityComponents||[]});result.dataset.adjusted='false';result.dataset.rawDvfEstimate=JSON.stringify(rawDvf);
 if(q('#validatedPrice'))q('#validatedPrice').value='';if(q('#validatedReason'))q('#validatedReason').value='';if(q('#retainedEstimateText'))q('#retainedEstimateText').textContent='';
 status.textContent=units.length>1?`${units.length} logements calculés séparément — ${d.nombre} références affichées dédoublonnées. Valeur indicative de l’ensemble.`:`${d.nombre} ventes filtrées — base statistique DVF et corrections détaillées ci-dessous.`;
 if(d.qualityChanged)status.textContent+=' État / travaux pris en compte : voir le calcul détaillé.';
 const table=d.comparables.map(c=>`<tr><td>${esc(c.date)}</td><td>${esc(c.surface)} m²</td><td>${fmt(c.prix)}</td><td>${fmt(c.prix_m2)}/m²</td></tr>`).join('');
 result.innerHTML=`<div class="estimationValueMain"><div class="estimationValueLabel">${d.qualityChanged?"Estimation indicative en l’état — hypothèse à vérifier":"Estimation du bien — valeur centrale"}</div><div class="estimationValueAmount">${fmt(d.centrale)}</div><div class="small">Valeur indicative après prise en compte de l’état et des ajustements déclarés</div></div><div class="estimationRange"><div><strong>Fourchette basse</strong><div class="estimationRangeAmount">${fmt(d.basse)}</div></div><div><strong>Fourchette haute</strong><div class="estimationRangeAmount">${fmt(d.haute)}</div></div></div><p class="estimationExplanation">Marge conventionnelle ±15 %, convention interne sans fondement statistique, indépendante de la dispersion des ventes ; ce n’est pas un intervalle de confiance. ${esc(d.avertissement)}</p><details><summary>Voir les ventes retenues</summary><div style="overflow:auto"><table><thead><tr><th>Date</th><th>Surface</th><th>Prix</th><th>Prix/m²</th></tr></thead><tbody>${table}</tbody></table></div></details><p><a href="${esc(window.estimiaTransactionSourceUrl(d.source))}" target="_blank" rel="noopener">Source des transactions</a></p>`;
 result.dataset.calculationPending='false';window.estimiaRecordPrice?.('calcul');window.estimiaRenderMarketEvidence?.();
}
// V14.23 (B07) : choix explicite face à une proposition DVF post-manuel.
window.estimiaDvfProposalChoice=choice=>{
 const result=q('#estimationResults'),status=q('#estimationStatus');
 let proposal=null;try{proposal=JSON.parse(result.dataset.dvfProposal||'null')}catch{}
 if(!proposal)return false;
 if(choice==='accept'){
  // V14.24 (C03) : l'acceptation exige que la proposition corresponde
  // encore aux données actuelles du bien et des ajustements.
  if(proposal.inputKey&&proposal.inputKey!==proposalKey()){invalidateDvfProposal('Proposition DVF périmée : le bien ou les ajustements ont changé depuis son calcul. Relancez le calcul DVF.');return false;}
  applyStatisticalResult(proposal.d,proposal.quality,proposal.units,proposal.rawDvf,proposal.rawBase);
  status.textContent='Proposition DVF acceptée par le conseiller : le parcours statistique remplace l’avis manuel. Validez le montant retenu avec justification.';
  renderMarketIndicators();displayAnnonces();
  return true;
 }
 invalidateDvfProposal();
 result.dataset.calculationPending='false';
 status.textContent='Avis de valeur manuel conservé : la proposition DVF de '+fmt(proposal.d.centrale)+' n’a pas été retenue.';
 clearMarketEvidence();renderMarketIndicators();
 return true;
};
window.estimiaQualityComponentsForExport=()=>{try{const box=q('#estimationResults'),base=JSON.parse(box.dataset.dvfBase||'null'),saved=JSON.parse(box.dataset.originalEstimate||'{}');if(!base||box.dataset.adjusted==='true')return [];const value=adjustQuality(base,qualityConfig());return value.centrale===saved.centrale?value.qualityComponents:[];}catch{return [];}};
const geometryKey=()=>JSON.stringify(['#cadCommune','#address','#type','#surfaceHab','#propertyUnitsJSON'].map(id=>q(id)?.value||''));
const proposalKey=()=>JSON.stringify([geometryKey(),...qualityIds.map(id=>q(id)?.value||'')]);
function calculateEstimate(options={}){
 const taskEpoch=dvfCaseEpoch;
 if(estimateTask){
  // V14.26 (E03) : une tâche d'un autre dossier ne bloque ni ne sert le
  // dossier courant ; le calcul demandé ici part après son règlement,
  // seulement si ce dossier est toujours ouvert.
  if(estimateTaskEpoch!==taskEpoch){queuedEstimateEpochs.set(taskEpoch,(queuedEstimateEpochs.get(taskEpoch)||0)+1);refreshEstimateButton();const runQueued=()=>{const left=(queuedEstimateEpochs.get(taskEpoch)||1)-1;if(left>0)queuedEstimateEpochs.set(taskEpoch,left);else queuedEstimateEpochs.delete(taskEpoch);refreshEstimateButton();return taskEpoch===dvfCaseEpoch?calculateEstimate(options):false;};return estimateTask.then(runQueued,runQueued);}
  if(options.reuseBase)pendingQualityEpoch=taskEpoch;return estimateTask;
 }
 const task=performEstimate(options.reuseBase===true).finally(()=>{
  if(estimateTask===task){estimateTask=null;estimateTaskEpoch=-1;}
  // V14.26 (E03) : le pendingQuality n'est consommé que si le dossier
  // courant est toujours celui qui l'a produit ; sinon il est abandonné
  // sans toucher au dossier ouvert entre-temps.
  const pending=pendingQualityEpoch;pendingQualityEpoch=null;
  if(pending!==null&&pending===taskEpoch&&pending===dvfCaseEpoch)scheduleQuality();
  refreshEstimateButton(); // F01 : l'état reflète le dossier courant
 });
 estimateTask=task;estimateTaskEpoch=taskEpoch;return estimateTask;
}
btn.addEventListener('click',calculateEstimate);
async function performEstimate(reuseBase=false){
 const startedEpoch=dvfCaseEpoch, staleCase=()=>startedEpoch!==dvfCaseEpoch;
 // V14.24 (C03) : toute nouvelle recherche DVF invalide l'ancienne
 // proposition, qu'elle aboutisse, refuse ou échoue.
 if(!reuseBase)invalidateDvfProposal();
 if(window.estimiaFicheReady)await window.estimiaFicheReady;
 if(staleCase())return false; // D01 : dossier changé pendant l'attente
 if(window.estimiaRequireSurfaces&&!window.estimiaRequireSurfaces())return false;
 let quality;try{quality=qualityConfig()}catch(e){q('#estimationResults').dataset.calculationPending='true';q('#estimationStatus').textContent=e.message+' Le dernier résultat reste affiché comme référence ; corrigez la saisie pour actualiser.';return false;}
 const inputKey=()=>JSON.stringify(['#cadCommune','#address','#type','#surfaceHab','#propertyUnitsJSON',...qualityIds].map(id=>q(id)?.value||''));
 const startedWith=inputKey(),startedGeometry=geometryKey();
 const commune=(q('#cadCommune')?.value||'').trim();
 const addr=(q('#address')?.value||'').trim();
 const typ=(q('#type')?.value||'').toLowerCase();
 const type_bien=(/appartement|studio/.test(typ))?'appartement':typ.includes('maison')||typ.includes('villa')?'maison':'';
 const surface=Number(q('#surfaceHab')?.value||0);
 const status=q('#estimationStatus'),result=q('#estimationResults');let cached=null;try{if(reuseBase&&result.dataset.dvfInputKey===geometryKey())cached=JSON.parse(result.dataset.dvfBase||'null')}catch{}
 if(!reuseBase&&result.dataset.manualEstimate!=='true')result.replaceChildren();result.dataset.dvfMedian='';result.dataset.dvfCount='';if(q('#validatedPrice')&&result.dataset.manualEstimate!=='true')q('#validatedPrice').value='';
 // V14.23 (B04) : immeuble mixte — le local commercial n'est jamais
 // estimé comme un appartement ; aucun total automatique trompeur.
 let earlyUnits=[];try{earlyUnits=JSON.parse(q('#propertyUnitsJSON')?.value||'[]')}catch{}
 const commercialUnits=earlyUnits.filter(u=>u.type&&!['appartement','maison'].includes(u.type));
 if(commercialUnits.length){
  const residentialSurface=earlyUnits.filter(u=>['appartement','maison'].includes(u.type)).reduce((v,u)=>v+Number(u.surface||0),0);
  const commercialSurface=commercialUnits.reduce((v,u)=>v+Number(u.surface||0),0);
  result.dataset.dvfRefusal='Immeuble mixte : surface résidentielle '+residentialSurface+' m² et surface commerciale '+commercialSurface+' m² séparées (total '+(residentialSurface+commercialSurface)+' m²). Le calcul automatique DVF logement ne s’applique pas au local commercial ; aucun total automatique n’est produit.';
  delete result.dataset.dvfBase;delete result.dataset.originalEstimate;result.dataset.dvfMedian='';result.dataset.dvfCount='';
  if(result.dataset.manualEstimate==='true'){result.dataset.calculationPending='false';status.textContent=result.dataset.dvfRefusal+' Avis de valeur manuel conservé : '+fmt(Number(q('#validatedPrice')?.value||0))+'.';}
  else{result.replaceChildren();result.dataset.calculationPending='false';status.textContent=result.dataset.dvfRefusal+' Saisissez un avis de valeur manuel justifié après analyse séparée du résidentiel et du commercial.';}
  clearMarketEvidence();return false;
 }
 if(!type_bien&&typ){result.dataset.dvfRefusal='Calcul automatique DVF non couvert pour ce type de bien ('+typ+') : analyse spécifique nécessaire, aucune estimation de logement appliquée.';status.textContent='Le calcul automatique DVF actuel couvre les maisons, appartements et studios. Ce type de bien ('+typ+') nécessite une analyse spécifique ; aucune estimation de logement n’est appliquée. Le dossier reste modifiable et enregistrable.';clearMarketEvidence();return false;}
 if(!type_bien||!Number.isFinite(surface)||surface<=0){status.textContent=!surface&&q('#surfaceHab')?.dataset.needsReview==='true'?'Une surface de pièce est à vérifier : corrigez la ligne signalée dans Surfaces calculées, ou renseignez une surface habitable globale confirmée, puis relancez le calcul. Aucun total partiel n’est utilisé.':'Renseignez le type maison/appartement et une surface habitable positive dans la fiche.';return false;}
 let code=(q('#cadCommune')?.dataset.insee||'').trim();
 if(!/^\d{5}$/.test(code))code=commune;
 if(!code && /lamalou/i.test(addr))code='34126';
 if(!code){status.textContent='Renseigne la commune dans le champ Cadastre (ex. Lamalou-les-Bains ou 34126).';return false;}
 // Le serveur accepte le nom et le résout en code INSEE avant toute requête DVF.
 if((code==='34240'||/lamalou/i.test(code)) && (/lamalou/i.test(addr)||/lamalou/i.test(commune)))code='34126';
 btn.disabled=true;status.textContent='Recherche des ventes réelles en cours…';
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),65000);
 try{
  let units=[];try{units=JSON.parse(q('#propertyUnitsJSON')?.value||'[]')}catch{}
  const fetchOne=async(area,type)=>{
   const u='/api/estimation/dvf?'+new URLSearchParams({commune:code,type_bien:type,surface:area});
   const resp=await fetch(u,{signal:controller.signal}),value=await resp.json();
   if(!resp.ok)throw Error(value.detail||'Erreur du service');return value;
  };
  let d;
  if(cached){d=cached;}else if(units.length>1){
   if(units.some(u=>!Number.isFinite(u.surface)||u.surface<=0))throw Error('Précisez la surface de chaque logement dans la dictée avant de calculer l’ensemble');
   if(Math.abs(units.reduce((v,u)=>v+u.surface,0)-surface)>.02)throw Error('Le total de la fiche diffère des surfaces des logements : corrigez les surfaces annoncées puis transformez la fiche');
   const values=await Promise.all(units.map(async unit=>({unit,value:await fetchOne(unit.surface,unit.type)})));
   const missing=values.filter(x=>x.value.status!=='indicatif');
   if(missing.length)throw Error('Estimation complète indisponible pour '+missing.map(x=>x.unit.label+' : '+(x.value.message||'ventes insuffisantes')).join(' ; ')+'. Aucun total partiel retenu');
   const refs=new Map();
   for(const {unit,value} of values)for(const c of value.comparables){
    const key=c.reference||[c.date,c.surface,c.prix].join('|');
    if(!refs.has(key))refs.set(key,{...c,logements:[]});
    const ref=refs.get(key);if(!ref.logements.includes(unit.label))ref.logements.push(unit.label);
   }
   const comparables=[...refs.values()].map(c=>({...c,date:c.date+' — '+c.logements.join(' / ')}));
   const sum=key=>values.reduce((total,x)=>total+Number(x.value[key]),0);
   d={status:'indicatif',centrale:sum('centrale'),basse:sum('basse'),haute:sum('haute'),prix_m2_median:'',nombre:comparables.length,comparables,unitBases:values,
    source:values[0].value.source,periode_debut:values.map(x=>x.value.periode_debut).sort()[0],periode_fin:values.map(x=>x.value.periode_fin).sort().at(-1),
    avertissement:'Ensemble de '+units.length+' logements : somme des estimations DVF calculées séparément selon leur surface. '+values.map(x=>x.unit.label+' ('+x.unit.surface.toLocaleString('fr-FR')+' m²) : '+fmt(x.value.centrale)).join(' ; ')+'. Base avant correction d’état ; une vente en bloc peut différer de la somme des lots.'};
  }else d=await fetchOne(surface,type_bien);
  if(staleCase())return false; // D01 : réponse tardive d'un autre dossier, ignorée
  if(geometryKey()===startedGeometry&&d.status==='indicatif'&&result.dataset.manualEstimate!=='true'){result.dataset.dvfBase=JSON.stringify(d);result.dataset.dvfInputKey=startedGeometry;}
  if(inputKey()!==startedWith){status.textContent='La fiche a changé pendant la recherche. Relancez le calcul sur les informations corrigées.';return false;}
  if(d.status!=='indicatif'){
   // V14.22 : motif conservé pour l'avis de valeur manuel ; aucun montant inventé.
   result.dataset.dvfRefusal=(d.message||'Données DVF insuffisantes')+(d.diagnostic?' (Diagnostic : '+d.diagnostic+')':'');
   delete result.dataset.dvfBase;delete result.dataset.originalEstimate;result.dataset.dvfMedian='';result.dataset.dvfCount='';
   if(result.dataset.manualEstimate==='true'){result.dataset.calculationPending='false';status.textContent=result.dataset.dvfRefusal+' Avis de valeur manuel conservé : '+fmt(Number(q('#validatedPrice')?.value||0))+'.';}
   else{result.replaceChildren();result.dataset.calculationPending='false';status.textContent=result.dataset.dvfRefusal+' Vous pouvez saisir ci-dessous un avis de valeur manuel justifié, après examen des comparables.';}
   clearMarketEvidence();return false;
  }
  const rawDvf={centrale:d.centrale,basse:d.basse,haute:d.haute},rawBase=JSON.parse(JSON.stringify(d));d=adjustQuality(d,quality);d.basse=round1000(d.centrale*.85);d.haute=round1000(d.centrale*1.15);
  // V14.23 (B07) : un DVF réussi après avis manuel devient une proposition
  // au choix de Damien ; l'avis manuel et son montant validé sont conservés
  // tant qu'il n'a pas explicitement accepté la proposition.
  if(result.dataset.manualEstimate==='true'){
   result.dataset.dvfProposal=JSON.stringify({d,quality,units,rawDvf,rawBase,inputKey:proposalKey()});
   result.dataset.dvfMedian='';result.dataset.dvfCount='';result.dataset.calculationPending='false';
   delete result.dataset.dvfBase;delete result.dataset.originalEstimate;
   result.innerHTML=result.innerHTML+`<div class="dvfProposal"><p><strong>Proposition DVF disponible : ${fmt(d.centrale)}</strong> (fourchette conventionnelle ${fmt(d.basse)} – ${fmt(d.haute)}, convention interne sans fondement statistique). Votre avis de valeur manuel de ${fmt(Number(q('#validatedPrice')?.value||0))} est conservé tant que vous n’acceptez pas cette proposition.</p><button type="button" id="acceptDvfProposal">Accepter la proposition DVF</button> <button type="button" id="keepManualEstimate">Conserver l’avis manuel</button></div>`;
   q('#acceptDvfProposal')?.addEventListener('click',()=>window.estimiaDvfProposalChoice('accept'));
   q('#keepManualEstimate')?.addEventListener('click',()=>window.estimiaDvfProposalChoice('keep'));
   status.textContent='Le calcul DVF aboutit désormais ('+fmt(d.centrale)+'), mais votre avis de valeur manuel est conservé. Choisissez explicitement : accepter la proposition DVF ou conserver l’avis manuel.';
   clearMarketEvidence();return true;
  }
  applyStatisticalResult(d,quality,units,rawDvf,rawBase);return true;
 }catch(e){if(staleCase())return false; // D01 : échec tardif d'un autre dossier, ignoré
  result.dataset.dvfRefusal=e.name==='AbortError'?'Recherche DVF interrompue : délai dépassé, aucun prix inventé.':'Transactions DVF indisponibles : '+e.message+'. Aucun montant calculé.';result.dataset.calculationPending=result.dataset.manualEstimate==='true'?'false':'true';if(reuseBase&&result.querySelector('.estimationValueLabel'))result.querySelector('.estimationValueLabel').textContent='Dernier résultat conservé — ajustements à corriger';status.textContent=e.name==='AbortError'?'La recherche DVF dépasse le délai prévu. Réessayez ou utilisez l’import DVF manuel. Aucun prix n’est inventé.':'Impossible de consulter les transactions : '+e.message+'. Aucun montant calculé.';return false;}
 finally{clearTimeout(timer);refreshEstimateButton();} // F01 : état selon le dossier courant uniquement
}


q('#dvfImport')?.addEventListener('click',async()=>{
 const f=q('#dvfZip')?.files?.[0],status=q('#dvfImportStatus');
 const commune=(q('#cadCommune')?.dataset.insee||q('#cadCommune')?.value||'').trim();
 if(!f||!commune){status.textContent='Choisir un ZIP DVF officiel et renseigner la commune.';return;}
 const btn=q('#dvfImport');btn.disabled=true;status.textContent='Import DVF en cours : cela peut prendre plusieurs minutes…';
 try{const fd=new FormData();fd.append('file',f);fd.append('commune',commune);
 const r=await fetch('/api/estimation/dvf/import',{method:'POST',body:fd});const d=await r.json();
 if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'Import impossible');status.textContent=d.message;
 }catch(e){status.textContent='Erreur import : '+e.message}finally{btn.disabled=false;}
});

const annoncesBtn=q('#launchAnnonces');
const manual=[];let found=[];
let roquesFound=[],roquesReady=false,marketDate='',marketEpoch=0;
function persistMarket(){if(window.estimiaRestoringCase)return;const e=q('#marketSnapshotJSON');if(e)e.value=JSON.stringify({found,manual,roquesFound,roquesReady,date:marketDate});}
function restoreMarket(){marketEpoch++;let v={};try{v=JSON.parse(q('#marketSnapshotJSON')?.value||'{}')}catch{}found=Array.isArray(v.found)?v.found:[];manual.splice(0,manual.length,...(Array.isArray(v.manual)?v.manual:[]));roquesFound=Array.isArray(v.roquesFound)?v.roquesFound:[];roquesReady=!!v.roquesReady;marketDate=v.date||'';displayRoques();displayAnnonces();}
document.addEventListener('estimia:case-ready',restoreMarket);

function estimationReference(){
 const approved=Number(q('#validatedPrice')?.value||0);if(approved>0)return approved;
 const value=q('#estimationResults .estimationValueAmount')?.textContent||'';
 const amount=Number(value.replace(/[^0-9,.-]/g,'').replace(',','.'));
 return Number.isFinite(amount)&&amount>0?amount:0;
}
function sameProperty(a,b){
 const normalize=x=>String(x||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]/g,'');
 if(a.url&&a.url===b.url)return true;
 const ref=x=>{let u=String(x.url||'');try{u=decodeURIComponent(u)}catch{}return u.match(/roques[^/]*?-(\d+)(?:$|[/?#])/i)?.[1]||u.match(/roques-immobilier\.com\/vente\/[^/]+\/[^/]+\/(\d+)-/i)?.[1]||'';};
 const ra=ref(a),rb=ref(b);if(ra&&rb&&ra===rb)return true;
 if(a.commune&&b.commune&&normalize(a.commune)!==normalize(b.commune))return false;
 const rooms=x=>String(x.titre||'').match(/(\d+)\s*pi[eè]ce(?:\(s\)|s)?/i)?.[1]||'';
 const roomsA=rooms(a),roomsB=rooms(b);if(roomsA&&roomsB&&roomsA!==roomsB)return false;
 const sa=Number(a.surface),sb=Number(b.surface),pa=Number(a.prix),pb=Number(b.prix);
 // Les surfaces peuvent différer d'un ou deux m² selon le portail.
 return sa>0&&sb>0&&pa>0&&pb>0&&Math.abs(sa-sb)<=Math.max(2,Math.min(sa,sb)*.015)&&Math.abs(pa-pb)<=Math.min(pa,pb)*.02;
}
function otherProperties(rows,roques){
 const kept=[];
 for(const row of rows){
  if(/roques/i.test(String(row.site||'')+' '+String(row.url||'')))continue;
  if(roques.some(r=>sameProperty(row,r))||kept.some(r=>sameProperty(row,r)))continue;
  kept.push(row);
 }
 return kept;
}
function comparableType(row){const text=String(row.type_bien||'')+' '+String(row.titre||'');if(/appartement|studio|duplex/i.test(text))return 'appartement';if(/maison|villa|mas\b/i.test(text))return 'maison';if(/terrain/i.test(text))return 'terrain';return '';}
function comparableRank(row,surface,commune,type){
 const norm=x=>String(x||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]/g,'');
 const area=Number(row.surface),kind=comparableType(row),same=norm(row.commune)===norm(commune),distance=Number(row.distance_km);
 return [kind&&kind!==type?2:kind?0:1,same?0:row.commune?1:2,Number.isFinite(distance)?distance:999,surface>0&&area>0?Math.abs(area/surface-1):999];
}
function closestAnnonces(rows,price,surface){
 const commune=q('#cadCommune')?.value||'',type=/appartement|studio/i.test(q('#type')?.value||'')?'appartement':'maison';
 const unique=[];for(const row of rows)if(Number(row.prix)>0&&!unique.some(a=>sameProperty(a,row)))unique.push(row);
 return unique.filter(row=>!comparableType(row)||comparableType(row)===type).sort((a,b)=>{const aa=comparableRank(a,surface,commune,type),bb=comparableRank(b,surface,commune,type);for(let i=0;i<aa.length;i++)if(aa[i]!==bb[i])return aa[i]-bb[i];return String(a.url).localeCompare(String(b.url));}).slice(0,6);
}
function visibleMarketRows(){if(!roquesReady)return [];const surface=Number(q('#surfaceHab')?.value||0);return [...roquesFound.slice(0,4),...closestAnnonces(otherProperties([...found,...manual],roquesFound),0,surface)];}
function marketIndicators(rows,surface,commune){
 const key=x=>String(x||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]/g,'');
 if(!(surface>0))return {count:0,median:0,minSurface:0,maxSurface:0,sample:[]};
 const sample=[];
 for(const row of rows){
  const area=Number(row.surface),price=Number(row.prix);
  if(!(price>0&&area>=surface*.75&&area<=surface*1.25))continue;
  const type=/appartement|studio/i.test(q('#type')?.value||'')?'appartement':'maison';if(comparableType(row)!==type)continue;
  // Le code INSEE du cadastre n'est pas un nom : les résultats du serveur
  // sont déjà limités à la commune demandée dans ce cas.
  const city=commune==='34126'?'Lamalou-les-Bains':commune;
  if(!row.commune||/^\d{5}$/.test(city)&&row.code_insee!==city||city&&!/^\d{5}$/.test(city)&&key(city)!==key(row.commune))continue;
  if(sample.some(x=>sameProperty(x,row)))continue;
  sample.push(row);
 }
 const values=sample.map(x=>Number(x.prix)/Number(x.surface)).sort((a,b)=>a-b);
 const median=values.length?(values[Math.floor((values.length-1)/2)]+values[Math.floor(values.length/2)])/2:0;
 return {count:sample.length,median:sample.length>=3?median:0,minSurface:surface*.75,maxSurface:surface*1.25,sample};
}
function renderMarketIndicators(){
 const box=q('#marketIndicators');if(!box)return;
 const result=q('#estimationResults'),surface=Number(q('#surfaceHab')?.value||0),commune=(q('#cadCommune')?.value||'').trim();
 const m=marketIndicators(visibleMarketRows(),surface,commune),dvf=Number(result?.dataset.dvfMedian||0),count=Number(result?.dataset.dvfCount||0);
 const central=Number((result?.querySelector('.estimationValueAmount')?.textContent||'').replace(/[^0-9,.-]/g,'').replace(',','.'));
 const retained=estimationReference(),today=new Date().toLocaleDateString('fr-FR');
 const period=[result?.dataset.periodStart,result?.dataset.periodEnd].filter(Boolean).join(' au ');
 const metricRows=[
 ['Prix médian des ventes DVF',result?.dataset.unitValuation==='true'?'Calcul distinct par logement — voir le détail de l’estimation':dvf?fmt(dvf)+'/m² — '+count+' ventes'+(period?' — du '+period:''):'Données insuffisantes'],
 ['Prix médian des annonces comparables',m.median?fmt(m.median)+'/m² — '+m.count+' annonces':'Échantillon insuffisant : '+m.count+' annonce(s), minimum 3'],
 ['Prix au m² de l’estimation statistique après ajustements',result?.dataset.manualEstimate==='true'?'Sans objet — avis de valeur manuel, aucune estimation statistique DVF':Number(result?.dataset.originalEstimate?JSON.parse(result.dataset.originalEstimate).centrale:central)>0&&surface>0?fmt(Number(result?.dataset.originalEstimate?JSON.parse(result.dataset.originalEstimate).centrale:central)/surface)+'/m²':'Estimation à calculer'],
 ['Prix au m² du montant retenu',retained>0&&surface>0?fmt(retained/surface)+'/m²':'Montant à définir'],
 ['Périmètre des annonces',commune+' — même type — surfaces de '+Math.round(m.minSurface)+' à '+Math.round(m.maxSurface)+' m² (±25 %)'],
 ...m.sample.map((a,i)=>['Référence annonces '+(i+1),(a.titre||a.site||'Annonce')+' — '+a.surface+' m² — '+fmt(a.prix)+' — '+fmt(Number(a.prix)/Number(a.surface))+'/m² — '+a.url]),
 ['Date de consultation des annonces',(found.length||roquesFound.length)?(marketDate||'Date non conservée dans cet ancien dossier'):'Recherche des annonces à lancer']];
 const mainRows=metricRows.filter(([k])=>!k.startsWith('Référence annonces ')),refs=metricRows.filter(([k])=>k.startsWith('Référence annonces '));
 const shortLinks=value=>{const raw=String(value),rx=/https?:\/\/[^\s<>"']+/g;let html='',last=0;for(const m of raw.matchAll(rx)){html+=esc(raw.slice(last,m.index));const href=safeAnnonceUrl(m[0]);html+=href?'<a href="'+esc(href)+'" target="_blank" rel="noopener noreferrer">Consulter l’annonce ↗</a>':esc(m[0]);last=m.index+m[0].length;}return html+esc(raw.slice(last));};
 const table=rows=>'<table><tbody>'+rows.map(([k,v])=>'<tr><th style="text-align:left;padding:8px">'+esc(k)+'</th><td data-export-value="'+esc(v)+'" style="padding:8px">'+shortLinks(v)+'</td></tr>').join('')+'</tbody></table>';
 box.innerHTML=table(mainRows)+(refs.length?'<details class="marketReferenceDetails"><summary>Voir les '+refs.length+' références utilisées pour la médiane</summary>'+table(refs)+'</details>':'')+'<p class="small">Repère calculé uniquement sur les annonces affichées, de même type identifié, de la commune et dans la plage ±25 %, après retrait des doublons probables. Les autres cartes servent seulement à explorer le marché. État, étage et prestations restent à vérifier sur les annonces originales. Prix demandés et non prix de vente. Aucune correction automatique de la valeur DVF.</p>';
 let advice=result?.dataset.unitValuation==='true'&&central?'Ensemble de logements : valeurs DVF calculées séparément. Le prix au m² global des annonces reste un repère ; son écart aux ventes ne corrige pas automatiquement la somme. Les corrections d’état et de travaux sont détaillées dans le calcul.':'Calculez l’estimation et recherchez les annonces pour obtenir un avis d’ajustement.';
 if(dvf&&m.median){
  const gap=(m.median/dvf-1)*100;
  advice='Écart annonces / ventes DVF : '+(gap>=0?'+':'')+gap.toFixed(1)+' %. ';
  advice+=Math.abs(gap)<=5?'Les deux repères sont proches : conserver la base DVF peut être cohérent, sous réserve des caractéristiques du bien.':gap>0?'Les prix demandés sont supérieurs aux ventes DVF. Une hausse ne se justifie que si l’état, l’emplacement et les prestations du bien la confirment ; cet écart n’est pas une hausse de marché démontrée.':'Les prix demandés sont inférieurs aux ventes DVF. Vérifiez la pertinence et l’ancienneté des ventes, les travaux et le positionnement du bien avant d’envisager une baisse.';
  if(m.count<5||count<5)advice+=' Échantillon réduit : conclusion fragile.';
 }
 if(q('#marketAdjustmentAdvice'))q('#marketAdjustmentAdvice').textContent=advice;
 if(q('#estRetainedPrice'))q('#estRetainedPrice').placeholder=central>0?String(central):'Montant à valider';
}
q('#validateRetainedEstimate')?.addEventListener('click',()=>{
 const status=q('#retainedEstimateText'),price=Number(q('#estRetainedPrice')?.value||0),reason=(q('#estAdjustmentReason')?.value||'').trim();
 const result=q('#estimationResults'),round=round1000;
 if(!(price>0&&price<=10000000)){status.textContent='Saisissez un montant positif valide.';return;}
 if(!reason){status.textContent='Indiquez la justification de votre décision avant de valider.';return;}
 // V14.23 (B07) : pas de validation pendant une requête DVF en cours, ni
 // tant qu'une proposition DVF post-manuel attend le choix de Damien.
 if(currentCalculationBusy()){status.textContent='Calcul du dossier en cours, programmé, en attente ou à actualiser après réouverture : attendez son résultat avant de valider un montant, afin qu’il n’efface pas votre validation.';return;}
 if(result.dataset.dvfProposal){status.textContent='Une proposition DVF attend votre choix : acceptez-la ou conservez l’avis manuel avant toute validation.';return;}
 const hasStatistical=!!result.querySelector('.estimationValueAmount')&&result.dataset.manualEstimate!=='true';
 if(!hasStatistical){
  // V14.23 (B01) : l'avis manuel subit le même contrôle surfaces que le
  // parcours statistique ; fiche vide ou surfaces en conflit = refus.
  if(window.estimiaRequireSurfaces&&!window.estimiaRequireSurfaces()){status.textContent='Avis manuel bloqué : corrigez d’abord le conflit de surfaces signalé, comme pour le calcul statistique.';return;}
  const type=(q('#type')?.value||'').trim(),surface=Number(q('#surfaceHab')?.value||0);
  const notes=String(q('#notes')?.value||'')+' '+String(q('#correction')?.value||'');
  const landLike=/terrain|garage|box|parking|local commercial|immeuble mixte/i.test(type);
  // V14.26 (E01/E02, D03/D04) : surface foncière distincte et dernière
  // valeur faisant foi. Seule une surface explicitement foncière compte
  // (« terrain/parcelle de X m² » sans garage/annexe interposé, ou unités
  // ares/hectares/centiares, chiffres ou toutes lettres) ; la présence du
  // mot « terrain » ne suffit pas et la surface d'un garage ou d'une
  // annexe n'est jamais la surface du terrain. Les mentions sont lues
  // dans l'ordre (notes puis correction) : une correction à 0 m² ou en
  // surface inconnue annule l'ancienne valeur, et inversement.
  const landInfo=(()=>{
   const text=notes.toLowerCase();
   const wordNum=s=>{const units={un:1,une:1,deux:2,trois:3,quatre:4,cinq:5,six:6,sept:7,huit:8,neuf:9,dix:10,onze:11,douze:12,treize:13,quatorze:14,quinze:15,seize:16,vingt:20,trente:30,quarante:40,cinquante:50,soixante:60,cent:100,mille:1000};const parts=s.split(/[\s-]+/).filter(x=>x&&x!=='et');if(!parts.length||parts.some(x=>!(x in units)))return NaN;let total=0,current=0;for(const x of parts){const v=units[x];if(v===100)current=(current||1)*100;else if(v===1000){total+=(current||1)*1000;current=0;}else current+=v;}return total+current;};
   const unitFactor=u=>/hectare|^ha$/.test(u)?10000:/^ares?$/.test(u)?100:1;
   const events=[]; // {index,value} value<=0 : zéro ou inconnue, annule l'ancien
   // Composantes ares/hectares/centiares/ha/ca adjacentes = une mention
   // (« 1 ha 15 a 20 ca », « un hectare et quinze ares ») ; une mention
   // séparée plus loin remplace la précédente.
   let group=null;
   for(const m of text.matchAll(/(\d[\d\s\u00a0\u202f]*(?:[.,]\d+)?|[a-zàâäéèêëîïôöùûüç]+(?:[\s-][a-zàâäéèêëîïôöùûüç]+){0,3}?)\s+(hectares?|ha|ares?|centiares?|ca|a)(?![0-9a-zà-ÿ²])/g)){
    if(m[2]==='a'&&!/\d/.test(m[1]))continue; // « a » seul seulement en chiffres (1 ha 15 a)
    const v=/\d/.test(m[1])?Number(m[1].replace(/[\s\u00a0\u202f]/g,'').replace(',','.')):(()=>{const toks=m[1].trim().split(/[\s-]+/);for(let n=Math.min(4,toks.length);n>=1;n--){const v=wordNum(toks.slice(-n).join(' '));if(Number.isFinite(v))return v;}return NaN;})();
    if(!Number.isFinite(v)||v<0)continue;
    const value=v*unitFactor(m[2]==='a'?'ares':m[2]),end=m.index+m[0].length;
    if(group&&/^[\s,;]*(et\s+)?$/.test(text.slice(group.end,m.index))){group.value+=value;group.end=end;}
    else{group={index:m.index,value,end};events.push(group);}
   }
   // Surface en m² seulement si explicitement rattachée au terrain, sans
   // garage/annexe interposé (« Terrain avec garage de 20 m² » refusé).
   const annexe='avec|garage|annexe|cave|box|parking|local|atelier|remise|abri|cabanon|maison|piscine|terrasse|dépendance|dependance';
   const m2Patterns=[
    new RegExp('(?:terrain|parcelle)(?:\\s+(?!'+annexe+'\\b)[a-zà-ÿ\'-]+){0,3}?\\s*(?:de\\s+|d[\'’]\\s*|[:=]\\s*)?(\\d[\\d\\s\\u00a0\\u202f]*(?:[.,]\\d+)?)\\s*(?:m²|m2)(?![0-9a-zà-ÿ²])','g'),
    /surface\s+(?:du\s+terrain|de\s+la\s+parcelle|foncière)\s*(?:de\s+|[:=]\s*)?(\d[\d\s\u00a0\u202f]*(?:[.,]\d+)?)\s*(?:m²|m2)(?![0-9a-zà-ÿ²])/g];
   for(const rx of m2Patterns)for(const m of text.matchAll(rx)){
    const v=Number(m[1].replace(/[\s\u00a0\u202f]/g,'').replace(',','.'));
    if(Number.isFinite(v)&&v>=0)events.push({index:m.index,value:v});
   }
   // Surface inconnue/non mesurée : mention annulante, à sa position.
   for(const m of text.matchAll(/(?:terrain|parcelle)[^.;0-9]{0,50}?(?:inconnue?|non\s+mesur\w*|non\s+renseign\w*|à\s+mesurer)|surface\s+(?:du\s+terrain\s+|de\s+la\s+parcelle\s+|foncière\s+)?inconnue/g))
    events.push({index:m.index,value:0});
   events.sort((a,b)=>a.index-b.index);
   const last=events.at(-1);
   return {surface:last&&last.value>0?last.value:0,unknown:!!last&&!(last.value>0)};
  })();
  const landSurface=landInfo.surface,unknownLand=landInfo.unknown;
  if(!type){status.textContent='Avis manuel refusé : fiche vide, renseignez d’abord le type de bien et ses surfaces.';return;}
  if(q('#surfaceHab')?.dataset.needsReview==='true'){status.textContent='Avis manuel bloqué : une surface est à vérifier dans la fiche avant validation.';return;}
  if(/terrain|parcelle/i.test(type)&&!(landSurface>0)){status.textContent='Avis manuel refusé : surface foncière positive et explicite exigée — le mot « terrain » ou la surface d’un garage/d’une annexe ne suffisent pas, et la dernière valeur mentionnée fait foi (0 m² ou surface inconnue = refus). Renseignez la surface du terrain (m², ares ou hectares) avant validation.';return;}
  if(landLike&&unknownLand&&!(landSurface>0)){status.textContent='Avis manuel refusé : terrain de surface inconnue — la surface d’un garage ou d’une annexe ne vaut pas surface foncière. Renseignez une surface de terrain positive et explicite avant validation.';return;}
  if(landLike&&!(surface>0)&&!(landSurface>0)){status.textContent='Avis manuel refusé : surface foncière absente, nulle ou inconnue. Renseignez une surface positive (m², ares ou hectares) avant validation.';return;}
  if(!landLike&&!(surface>0)){status.textContent='Avis manuel refusé : aucune surface positive renseignée pour ce bien.';return;}
  // L'avis manuel suppose un refus/indisponibilité DVF constaté, un type
  // non couvert, ou la révision d'un avis manuel existant (B02 : après
  // invalidation, relancer le calcul ou réexaminer avant revalidation).
  if(result.dataset.manualEstimate!=='true'&&!result.dataset.dvfRefusal&&!landLike){status.textContent='Lancez d’abord le calcul DVF : l’avis de valeur manuel intervient si le DVF refuse, est indisponible, ou pour un type non couvert.';return;}
 }
 if(!hasStatistical){
  // V14.22 — avis de valeur manuel : DVF refusé/indisponible ou non couvert.
  // Aucune estimation statistique ni nombre de ventes retenues n'est inventé.
  const refusal=result.dataset.dvfRefusal||'Aucune estimation statistique DVF disponible pour ce dossier.';
  const basse=Math.max(1,Math.min(price,round(price*.85))),haute=Math.max(price,round(price*1.15));
  result.innerHTML=`<div class="estimationValueMain"><div class="estimationValueLabel">Avis de valeur manuel — montant retenu par le conseiller</div><div class="estimationValueAmount">${fmt(price)}</div><div class="small">Montant saisi manuellement après examen des comparables ; aucune estimation statistique DVF n’a été produite</div></div><div class="estimationRange"><div><strong>Fourchette basse</strong><div class="estimationRangeAmount">${fmt(basse)}</div></div><div><strong>Fourchette haute</strong><div class="estimationRangeAmount">${fmt(haute)}</div></div></div><p class="estimationExplanation">Avis de valeur manuel, sans estimation statistique. Motif : ${esc(refusal)} Marge conventionnelle ±15 % autour du montant retenu, convention interne sans fondement statistique, arrondie au millier ; ce n’est pas un intervalle de confiance. Justification du conseiller : ${esc(reason)}</p>`;
  result.dataset.adjusted='true';result.dataset.manualEstimate='true';result.dataset.dvfRefusal=refusal;delete result.dataset.manualStale;delete result.dataset.manualInvalidated;delete result.dataset.dvfProposal;
  result.dataset.dvfMedian='';result.dataset.dvfCount='';result.dataset.calculationPending='false';
  delete result.dataset.originalEstimate;delete result.dataset.dvfBase;delete result.dataset.rawDvfEstimate;delete result.dataset.unitValuation;
  q('#validatedPrice').value=String(price);q('#validatedReason').value=reason;
  status.textContent='Avis de valeur manuel validé : '+fmt(price)+' — '+reason+' (sans estimation statistique DVF)';
  window.estimiaRecordPrice?.('retenu');
  clearMarketEvidence();
  renderMarketIndicators();displayAnnonces();if(roquesFound.length||found.length)loadRoques();
  q('#validatedPrice').dispatchEvent(new Event('input',{bubbles:true}));
  return;
 }
 if(!result.dataset.originalEstimate){const read=el=>Number((el?.textContent||'').replace(/[^0-9,.-]/g,'').replace(',','.'));result.dataset.originalEstimate=JSON.stringify({centrale:read(result.querySelector('.estimationValueAmount')),basse:read(result.querySelectorAll('.estimationRangeAmount')[0]),haute:read(result.querySelectorAll('.estimationRangeAmount')[1])});}
 const original=JSON.parse(result.dataset.originalEstimate);
 result.querySelector('.estimationValueAmount').textContent=fmt(price);
 result.querySelectorAll('.estimationRangeAmount')[0].textContent=fmt(Math.max(1,Math.min(price,round(price*.85))));
 result.querySelectorAll('.estimationRangeAmount')[1].textContent=fmt(Math.max(price,round(price*1.15)));
 result.querySelector('.estimationValueLabel').textContent='Estimation du bien — montant retenu';
 const subtitle=result.querySelector('.estimationValueMain .small');if(subtitle)subtitle.textContent='Montant retenu — marge conventionnelle ±15 % (convention interne sans fondement statistique), arrondie au millier';
 result.dataset.adjusted='true';delete result.dataset.manualEstimate;
 const warning=result.querySelector('.estimationExplanation');if(warning)warning.textContent='Estimation ajustée et validée. Marge conventionnelle ±15 %, convention interne sans fondement statistique, sans lien avec la dispersion des ventes. Justification : '+reason;
 let ref=result.querySelector('.originalEstimateReference');if(!ref){ref=document.createElement('p');ref.className='originalEstimateReference small screenOnly';result.querySelector('.estimationRange').after(ref);}
 ref.textContent='Proposition initiale ESTIM’IA : '+fmt(original.centrale)+' — basse '+fmt(original.basse)+' / haute '+fmt(original.haute)+'. Référence conservée uniquement à l’écran.';
 q('#validatedPrice').value=String(price);q('#validatedReason').value=reason;
 status.textContent='Montant retenu et validé : '+fmt(price)+' — '+reason;
 window.estimiaRecordPrice?.('retenu');
 renderMarketIndicators();displayAnnonces();if(roquesFound.length||found.length)loadRoques();
 q('#validatedPrice').dispatchEvent(new Event('input',{bubbles:true}));
});
for(const id of ['#surfaceHab','#surfaceCarrez','#type','#cadCommune','#address','#cadSection','#cadParcel','#notes','#correction','#propertyUnitsJSON'])q(id)?.addEventListener('input',()=>{
 const wasValidated=!!(q('#validatedPrice')?.value||q('#estimationResults')?.dataset.manualEstimate==='true'||q('#estimationResults')?.dataset.adjusted==='true');
 if(q('#validatedPrice'))q('#validatedPrice').value='';if(q('#validatedReason'))q('#validatedReason').value='';
 // V14.23 (B02) : l'ancien montant et son ancienne justification sont
 // effacés des champs de saisie : aucune revalidation silencieuse après
 // modification du bien, revalidation explicite exigée.
 if(q('#estRetainedPrice'))q('#estRetainedPrice').value='';
 if(q('#estAdjustmentReason'))q('#estAdjustmentReason').value='';
 if(q('#retainedEstimateText'))q('#retainedEstimateText').textContent=wasValidated?'Le bien a été modifié : l’ancien montant validé est invalidé. Réexaminez le bien, puis revalidez explicitement un montant avec une nouvelle justification.':'Le bien a été modifié : recalculer l’estimation avant validation.';
 if(q('#qualityAdjustmentStatus'))q('#qualityAdjustmentStatus').textContent='';
 const result=q('#estimationResults');if(result){result.replaceChildren();result.dataset.dvfMedian='';result.dataset.dvfCount='';delete result.dataset.unitValuation;delete result.dataset.originalEstimate;delete result.dataset.adjusted;delete result.dataset.dvfBase;delete result.dataset.dvfInputKey;delete result.dataset.calculationPending;delete result.dataset.manualEstimate;delete result.dataset.dvfRefusal;delete result.dataset.dvfProposal;delete result.dataset.manualStale;if(wasValidated)result.dataset.manualInvalidated='true';clearMarketEvidence();}
 found=[];roquesFound=[];roquesReady=false;displayRoques();displayAnnonces();
});
document.addEventListener('estimia:condition-changed',()=>scheduleQuality());
function scheduleQuality(){
 clearTimeout(qualityTimer);qualityTimerEpoch=null;const result=q('#estimationResults');
 if(result.dataset.manualEstimate==='true'){result.dataset.calculationPending='false';invalidateDvfProposal('État/travaux modifiés : la proposition DVF en attente est invalidée.');{result.dataset.manualStale='true';if(q('#estAdjustmentReason')&&q('#estAdjustmentReason').value===q('#validatedReason')?.value)q('#estAdjustmentReason').value='';q('#qualityAdjustmentStatus').textContent='État/travaux modifiés : l’avis de valeur manuel n’est pas recalculé automatiquement et doit être revalidé explicitement avec une nouvelle justification (montant inchangé ou révisé).';if(q('#retainedEstimateText'))q('#retainedEstimateText').textContent='Avis manuel à revalider après modification de l’état ou des travaux : nouvelle justification exigée.';}return;}
 if(estimateTask&&estimateTaskEpoch===dvfCaseEpoch){pendingQualityEpoch=dvfCaseEpoch;result.dataset.calculationPending='true';return;}
 if(!result.dataset.dvfBase&&!result.querySelector('.estimationValueAmount')){q('#qualityAdjustmentStatus').textContent='Les ajustements sont enregistrés. Calculez les ventes DVF pour obtenir une première estimation.';return;}
 result.dataset.calculationPending='true';q('#estimationStatus').textContent=result.dataset.dvfBase?'Actualisation des montants avec les ajustements saisis…':'Rechargement de la base DVF de cet ancien dossier pour recalculer les ajustements…';
 const timerEpoch=dvfCaseEpoch;qualityTimerEpoch=timerEpoch;
 qualityTimer=setTimeout(async()=>{if(qualityTimerEpoch===timerEpoch)qualityTimerEpoch=null;if(timerEpoch!==dvfCaseEpoch)return;const ok=await calculateEstimate({reuseBase:true});if(ok&&timerEpoch===dvfCaseEpoch){renderMarketIndicators();displayAnnonces();if(roquesFound.length)loadRoques({calculate:false});}},220);
}
q('#estWorkBudget')?.addEventListener('input',()=>{const value=q('#estWorkBudget').value;if(value!==''&&Number(value)>=0)q('#estQualityMode').value='budget';else if(value===''&&q('#estQualityMode').value==='budget')q('#estQualityMode').value='etat';});
q('#estQualityRate')?.addEventListener('input',()=>{if(q('#estQualityRate').value!=='')q('#estQualityMode').value='etat';});
for(const id of qualityIds.filter(id=>!['#notes','#correction'].includes(id)))q(id)?.addEventListener('input',scheduleQuality);
window.estimiaEnsureCurrentEstimate=async()=>{
 const result=q('#estimationResults');
 // V14.28 (G01) : la préparation de l'export ne recalcule jamais en
 // silence par-dessus un montant validé : elle refuse proprement, en
 // préservant montant et justification, et laisse le recalcul en attente
 // se terminer ; revalidation explicite ensuite.
 if(result.dataset.calculationPending==='true'&&result.dataset.manualEstimate!=='true'&&q('#validatedPrice')?.value)throw Error('Recalcul à actualiser en attente : l’export est refusé pour ne pas effacer en silence le montant validé et sa justification. Attendez la fin du recalcul, puis revalidez explicitement le montant avant l’impression ou le téléchargement.');
 if(result.dataset.manualEstimate==='true')result.dataset.calculationPending='false';
 clearTimeout(qualityTimer);qualityTimerEpoch=null;
 if(result.dataset.calculationPending==='true'){
  if(estimateTask&&estimateTaskEpoch===dvfCaseEpoch)await estimateTask;
  if(result.dataset.calculationPending==='true')await calculateEstimate({reuseBase:true});
  if(result.dataset.calculationPending==='true')throw Error('Les ajustements ne permettent pas un calcul valide. Corrigez-les avant l’impression ou le téléchargement.');
 }
};
q('#estCondition')?.addEventListener('input',()=>{q('#estCondition').dataset.qualityManual='true';});
for(const id of qualityIds)q(id)?.addEventListener('change',()=>q(id).dispatchEvent(new Event('input',{bubbles:true})));
document.addEventListener('estimia:estimation-restored',()=>{invalidateDvfProposal('Proposition DVF restaurée retirée : relancez le calcul DVF pour obtenir une proposition à jour ; votre avis manuel est conservé.');if(q('#estimationResults')?.dataset.calculationPending==='true')scheduleQuality();renderMarketIndicators();if(q('#retainedEstimateText'))q('#retainedEstimateText').textContent=q('#estimationResults')?.dataset.manualEstimate==='true'?'Avis de valeur manuel restauré : '+fmt(Number(q('#validatedPrice')?.value||0))+' (sans estimation statistique DVF)':q('#estimationResults')?.dataset.adjusted==='true'?'Estimation modifiée restaurée : '+fmt(Number(q('#validatedPrice')?.value||0)):'';});
function safeAnnonceUrl(value){
 try{const u=new URL(value);return ['https:','http:'].includes(u.protocol)?u.href:'';}catch{return '';}
}
function displayAnnonces(){
 persistMarket();renderMarketIndicators();
 const target=q('#annoncesResults');if(!target)return;
 const all=[...found,...manual],price=estimationReference();
 if(!all.length){target.textContent='Aucun comparable affichable.';return;}
 if(!roquesReady){target.textContent='La comparaison attend la fin de la recherche Roques. Relancez la recherche Roques si elle a échoué.';return;}
 const eligible=otherProperties(all,roquesFound);
 const surface=Number(q('#surfaceHab')?.value||0);
 const rows=closestAnnonces(eligible,0,surface);
 const selection=`${rows.length} autre(s) annonce(s) après retrait des doublons probables — classement par type identifié, commune, distance disponible et proximité de surface, indépendant du prix estimé. État, étage et prestations à vérifier.`;
 target.innerHTML=`<p class="small">${esc(selection)}</p><div class="annoncesCards">${rows.map(a=>{
  const photo=safeAnnonceUrl(a.photo),url=safeAnnonceUrl(a.url);
  return `<article class="annonceCard"><div class="annoncePhoto">${photo?`<img src="${esc(photo)}" alt="${esc(a.titre||'Photo du bien')}" loading="lazy" referrerpolicy="no-referrer">`:''}<span class="annonceNoPhoto" ${photo?'hidden':''}>Photo non disponible</span></div><div class="annonceBody"><div class="annonceAgency">${esc(a.site||'Ajout manuel')}</div><h4>${esc(a.titre||'Bien proposé à la vente')}</h4><p class="annonceDescription">${esc(a.description||'Caractéristiques à consulter dans l’annonce.')}</p><div class="annoncePrice">${fmt(a.prix)}</div><div class="small">Prix affiché${a.surface?' · '+esc(a.surface)+' m² · '+fmt(Number(a.prix)/Number(a.surface))+'/m²':''} · ${esc(marketIndicators(visibleMarketRows(),Number(q('#surfaceHab')?.value||0),q('#cadCommune')?.value||'').sample.some(r=>r.url===a.url)?'Inclus dans le repère annonces':'Hors repère statistique')}</div>${url?`<a class="annonceLink" href="${esc(url)}" target="_blank" rel="noopener noreferrer">Voir l’annonce ↗</a>`:''}</div></article>`;
 }).join('')}</div><p class="small">Annonces proposées à la vente ; disponibilité à confirmer. Les prix affichés ne sont pas des prix de vente constatés.</p>`;
}
q('#annoncesResults')?.addEventListener('error',event=>{
 if(event.target.tagName==='IMG'){event.target.hidden=true;event.target.parentElement.querySelector('.annonceNoPhoto').hidden=false;}
},true);
// Reclasser les cartes lorsqu'une nouvelle estimation est calculée.
if(q('#estimationResults'))new MutationObserver(()=>displayAnnonces()).observe(q('#estimationResults'),{childList:true,subtree:true,characterData:true});
annoncesBtn?.addEventListener('click',async()=>{
 const epoch=marketEpoch,started=geometryKey();
 const raw=(q('#cadCommune')?.value||'').trim();const addr=(q('#address')?.value||'').trim();
 const commune=/^\d{5}$/.test(raw)?(raw==='34126'?'Lamalou-les-Bains':raw):raw||(/lamalou/i.test(addr)?'Lamalou-les-Bains':'');
 const typ=(q('#type')?.value||'').toLowerCase();const type_bien=(/appartement|studio/.test(typ))?'appartement':typ.includes('maison')||typ.includes('villa')?'maison':'';
 const surface=Number(q('#surfaceHab')?.value||0);const status=q('#annoncesStatus');
 const links=q('#annoncesLinks');
 if(links){
  const term=type_bien+' vente '+commune;
  const urls=[['Google – annonces immobilières','https://www.google.com/search?q='+encodeURIComponent(term+' site:seloger.com OR site:bienici.com OR site:leboncoin.fr')],['SeLoger – recherche','https://www.google.com/search?q='+encodeURIComponent(term+' site:seloger.com')],['Bien’ici – recherche','https://www.google.com/search?q='+encodeURIComponent(term+' site:bienici.com')],['Leboncoin – recherche','https://www.google.com/search?q='+encodeURIComponent(term+' site:leboncoin.fr')],['Agences locales','https://www.google.com/search?q='+encodeURIComponent(term+' agence immobilière')]];
  links.replaceChildren(document.createTextNode('Recherches directes (ouvrent les sites de recherche, pas des annonces vérifiées) : '));
  for(const [label,url] of urls){const a=document.createElement('a');a.href=url;a.target='_blank';a.rel='noopener noreferrer';a.textContent=label;a.style.marginRight='12px';links.append(a);}
 }

 if(!commune||!type_bien){status.textContent='Renseigne la commune (nom), et le type maison/appartement. Si le cadastre contient seulement un code INSEE, saisis le nom de la commune dans l’adresse.';return;}
 if(/^\d{5}$/.test(commune)){status.textContent='Nom de commune nécessaire pour rechercher les annonces (le code INSEE seul ne suffit pas).';return;}
 annoncesBtn.disabled=true;status.textContent='Recherche des catalogues, indépendante du calcul d’estimation…';
 const controller=new AbortController();let timer;
 try{
  const roquesTask=loadRoques({calculate:false});
  timer=setTimeout(()=>controller.abort(),25000);
  const res=await fetch('/api/estimation/annonces?'+new URLSearchParams({commune,type_bien,surface}),{signal:controller.signal});const d=await res.json();if(epoch!==marketEpoch||started!==geometryKey())return;if(!res.ok)throw Error(d.detail||'Erreur serveur');found=d.annonces||[];marketDate=new Date().toLocaleDateString('fr-FR');
 if(links && d.recherches_agences?.length){
  links.replaceChildren(document.createTextNode('Agences et réseaux — recherches directes (liens de recherche, annonces à vérifier) : '));
  for(const item of d.recherches_agences){
   const a=document.createElement('a');a.href=item.url;a.target='_blank';a.rel='noopener noreferrer';a.textContent=item.nom;a.style.marginRight='12px';links.append(a);
  }
 }
 status.textContent=(d.message||'Recherche terminée.')+(d.limites?' '+d.limites:'');displayAnnonces();await roquesTask;}
 catch(e){if(epoch!==marketEpoch||started!==geometryKey())return;status.textContent=(e.name==='AbortError'?'Le catalogue ne répond pas dans le délai prévu. Utilisez les liens de recherche.':'Recherche indisponible : '+e.message);found=[];displayAnnonces();}
 finally{clearTimeout(timer);annoncesBtn.disabled=false;}
});
q('#addAnnonce')?.addEventListener('click',()=>{
 const url=q('#annonceUrl').value.trim(),price=Number(q('#annoncePrix').value),surface=Number(q('#annonceSurface').value);
 let parsed;try{parsed=new URL(url);}catch{q('#annoncesStatus').textContent='Lien invalide.';return;}
 if(!['http:','https:'].includes(parsed.protocol)||!price||!surface||price<15000||surface<12){q('#annoncesStatus').textContent='Indique un lien HTTP(S), un prix et une surface valides.';return;}
 if([...manual,...found].some(x=>x.url===url)){q('#annoncesStatus').textContent='Ce lien figure déjà dans le tableau.';return;}
 manual.push({url,prix:price,surface,prix_m2:Math.round(price/surface),site:parsed.hostname,titre:'Comparable ajouté et vérifié manuellement'});displayAnnonces();
 q('#annoncesStatus').textContent='Comparable ajouté au tableau pour cette session.';
});

function displayRoques(){
 persistMarket();renderMarketIndicators();const target=q('#roquesResults');if(!target)return;
 target.innerHTML=`<div class="annoncesCards">${roquesFound.slice(0,4).map(a=>{
 const photo=safeAnnonceUrl(a.photo),url=safeAnnonceUrl(a.url);
  return `<article class="annonceCard"><div class="annoncePhoto">${photo?`<img src="${esc(photo)}" alt="${esc(a.titre||'Photo du bien')}" loading="lazy" referrerpolicy="no-referrer">`:''}<span class="annonceNoPhoto" ${photo?'hidden':''}>Photo non disponible</span></div><div class="annonceBody"><div class="annonceAgency">${esc(a.site||'Ajout manuel')}</div><h4>${esc(a.titre||'Bien proposé à la vente')}</h4><p class="annonceDescription">${esc(a.description||'Caractéristiques à consulter dans l’annonce.')}</p><div class="annoncePrice">${fmt(a.prix)}</div><div class="small">Prix affiché${a.surface?' · '+esc(a.surface)+' m² · '+fmt(Number(a.prix)/Number(a.surface))+'/m²':''} · ${esc(marketIndicators(visibleMarketRows(),Number(q('#surfaceHab')?.value||0),q('#cadCommune')?.value||'').sample.some(r=>r.url===a.url)?'Inclus dans le repère annonces':'Hors repère statistique')}</div>${url?`<a class="annonceLink" href="${esc(url)}" target="_blank" rel="noopener noreferrer">Voir l’annonce ↗</a>`:''}</div></article>`;

 }).join('')}</div>`;
}
q('#roquesResults')?.addEventListener('error',event=>{
 if(event.target.tagName==='IMG'){event.target.hidden=true;event.target.parentElement.querySelector('.annonceNoPhoto').hidden=false;}
},true);
async function loadRoques(options={}){
 const epoch=marketEpoch;
 const status=q('#roquesStatus'),button=q('#launchRoques');if(!status||button.disabled)return;
 const price=0;
 let commune=(q('#cadCommune')?.value||'').trim();
 if(!commune&&/lamalou/i.test(q('#address')?.value||''))commune='Lamalou-les-Bains';
 const type=(q('#type')?.value||'').toLowerCase(),type_bien=(/appartement|studio/.test(type))?'appartement':/maison|villa/.test(type)?'maison':'';
 if(!commune||!type_bien){roquesReady=true;status.textContent='Renseignez la commune et le type du bien.';return;}
 roquesReady=false;roquesFound=[];displayRoques();displayAnnonces();
 button.disabled=true;status.textContent='Recherche Roques : commune du bien puis communes voisines…';
 let stale=false;const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),25000);
 try{
  const r=await fetch('/api/estimation/roques?'+new URLSearchParams({commune,type_bien,prix:price,surface:Number(q('#surfaceHab')?.value||0)}),{signal:controller.signal});const d=await r.json();
  if(epoch!==marketEpoch)return;if((q('#cadCommune')?.value||'').trim()!==commune){stale=true;return;}
  if(!r.ok)throw Error(d.detail||'Catalogue inaccessible');roquesFound=d.annonces||[];roquesReady=true;displayRoques();status.textContent=d.message;
 }catch(e){if(epoch!==marketEpoch)return;roquesFound=[];roquesReady=true;displayRoques();status.textContent=e.name==='AbortError'?'Recherche trop longue. Réessayez.':'Recherche Roques indisponible : '+e.message;}
 finally{clearTimeout(timer);button.disabled=false;displayAnnonces();if(stale)setTimeout(()=>loadRoques({calculate:false}),0);}
}
window.estimiaMarketTools={select:closestAnnonces,indicators:marketIndicators,sameProperty};
q('#launchRoques')?.addEventListener('click',loadRoques);

})();
