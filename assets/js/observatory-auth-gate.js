import {initializeApp} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-app.js";
import {getAuth,onAuthStateChanged,signInWithEmailAndPassword,signOut,sendPasswordResetEmail,sendEmailVerification,reload} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-auth.js";
import {getFirestore,doc,getDocFromServer,onSnapshot} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-firestore.js";
import {firebaseConfig} from "../../restricted/firebase-config.js?v=internal-storage-20261016";
const $=id=>document.getElementById(id),root=new URL("../../",import.meta.url);
const auth=getAuth(initializeApp(firebaseConfig)),db=getFirestore();
const payload=document.body.dataset.payload;
const texts={
pt:["Observatório Global de Tráfico de Animais","Monitoramento, análise e inteligência para a conservação da fauna silvestre.","Acesso restrito","Entre com sua conta autorizada.","E-mail","Senha","Entrar no Observatório","Solicitar acesso","Esqueci minha senha","Verificar novamente","Sair","Verificando autorização…","Conta ainda não aprovada. Solicite acesso pelo NIMF.","Confirme seu e-mail.","Reenviar confirmação","Não foi possível verificar a autorização. Tente novamente.","Não foi possível entrar. Confira seus dados.","Se a conta existir, você receberá instruções por e-mail.","Link de confirmação solicitado.","Monitoramento global","Dados oficiais e abertos","Inteligência prospectiva","Programa de Inteligência para Conservação","Administração de acessos"],
en:["Illegal Wildlife Trafficking Global Observatory","Monitoring, analysis and intelligence for wildlife conservation.","Restricted access","Sign in with your approved account.","Email","Password","Access the Observatory","Request access","Forgot password","Check again","Sign out","Checking authorization…","Account not approved yet. Request access through NIMF.","Verify your email.","Resend verification","Authorization could not be verified. Try again.","Could not sign in. Check your credentials.","If the account exists, you will receive email instructions.","Verification link requested.","Global monitoring","Official and open data","Prospective intelligence","Conservation Intelligence Program","Access administration"],
es:["Observatorio Global de Tráfico de Animales","Monitoreo, análisis e inteligencia para la conservación de la fauna silvestre.","Acceso restringido","Ingrese con su cuenta autorizada.","Correo electrónico","Contraseña","Ingresar al Observatorio","Solicitar acceso","Olvidé mi contraseña","Verificar nuevamente","Salir","Verificando autorización…","Cuenta aún no aprobada. Solicite acceso por NIMF.","Verifique su correo.","Reenviar confirmación","No se pudo verificar la autorización. Inténtelo de nuevo.","No se pudo ingresar. Compruebe sus credenciales.","Si la cuenta existe, recibirá instrucciones por correo.","Enlace de confirmación solicitado.","Monitoreo global","Datos oficiales y abiertos","Inteligencia prospectiva","Programa de Inteligencia para la Conservación","Administración de acceso"]};
const valid=v=>Object.hasOwn(texts,v);
let lang="en";try{const s=localStorage.getItem("observatory-language"),p=new URL(location.href).searchParams.get("lang");lang=valid(s)?s:valid(p)?p:"en";}catch{}
let status=11,epoch=0,rendered=false,expectedUid=null,unwatch,interval,checking=false;
const t=i=>texts[lang][i];
function message(i){status=i;if($("gate-status"))$("gate-status").textContent=i==null?"":t(i);}
function translate(){document.documentElement.lang=lang;document.title=t(0);document.querySelectorAll("[data-txt]").forEach(el=>el.textContent=t(Number(el.dataset.txt)));$("gate-lang").value=lang;message(status);}
function waiting(user,i){$("gate-form").hidden=!!user;$("gate-account").hidden=!user;$("gate-resend").hidden=!user||user.emailVerified;message(i);}
function approved(s){return s.exists()&&s.data().approved===true;}
function lock(){if(!rendered)return;unwatch?.();clearInterval(interval);document.documentElement.style.visibility="hidden";location.reload();}
async function evaluate(user){
 const e=++epoch;
 if(rendered){if(!user||user.uid!==expectedUid||!user.emailVerified)lock();return;}
 if(!user){waiting(null,null);return;}
 waiting(user,11);if(!user.emailVerified){waiting(user,13);return;}
 try{
 const ref=doc(db,"access",user.uid),snap=await getDocFromServer(ref);
 if(e!==epoch||auth.currentUser?.uid!==user.uid)return;
 if(!approved(snap)){waiting(user,12);return;}
 const response=await fetch(new URL(payload,location.href),{cache:"no-store"});
 if(!response.ok)throw Error("Payload unavailable");
 const html=await response.text();
 if(!html.toLowerCase().includes("<html"))throw Error("Invalid payload");
 const fresh=await getDocFromServer(ref);
 if(e!==epoch||auth.currentUser?.uid!==user.uid)return;
 if(!approved(fresh)){waiting(user,12);return;}
 unlock(user,fresh.data(),html);
 }catch{if(e===epoch&&!rendered)waiting(user,15);}
}
function unlock(user,access,html){
 expectedUid=user.uid;rendered=true;
 document.open();document.write(html);document.close();
 const setup=()=>{
 if(!document.body)return;
 const bar=document.createElement("div");bar.id="observatory-session-controls";bar.style.cssText="position:fixed;bottom:12px;left:12px;z-index:2147483000;display:flex;gap:5px;align-items:center;padding:5px;background:#10251e;border:1px solid #45675a;border-radius:8px;color:white;font:12px system-ui";
 const button=document.createElement("button");button.type="button";button.textContent=t(10);button.style.cssText="background:#285e49;color:white;border:0;border-radius:5px;padding:8px 12px;cursor:pointer";button.addEventListener("click",async()=>{document.documentElement.style.visibility="hidden";try{await signOut(auth);}finally{lock();}});bar.append(button);
 if(access.admin===true&&user.email?.trim().toLowerCase()==="acarvalho@wcs.org"){const a=document.createElement("a");a.href=new URL("restricted/secure.html",root).href;a.textContent=t(23);a.style.cssText="color:white;padding:6px";bar.append(a);}
 document.body.append(bar);
 const ref=doc(db,"access",user.uid);
 unwatch=onSnapshot(ref,{includeMetadataChanges:true},s=>{if(!s.metadata.fromCache&&!approved(s))lock();},()=>lock());
 const recheck=async()=>{if(checking||!rendered)return;checking=true;try{if(auth.currentUser?.uid!==expectedUid)throw Error("Session ended");await reload(auth.currentUser);if(!auth.currentUser?.emailVerified||!approved(await getDocFromServer(ref)))throw Error("Access revoked");}catch{lock();}finally{checking=false;}};
 interval=setInterval(recheck,60000);window.addEventListener("focus",recheck);
 window.addEventListener("pagehide",e=>{if(e.persisted)document.documentElement.style.visibility="hidden";});window.addEventListener("pageshow",e=>{if(e.persisted)location.reload();});
 window.ObservatoryLanguage?.subscribe(v=>{if(valid(v)){lang=v;button.textContent=t(10);if(bar.querySelector("a"))bar.querySelector("a").textContent=t(23);}});
 void recheck();
 };
 if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",setup,{once:true});else setup();
}
$("gate-lang").addEventListener("change",e=>{lang=e.target.value;try{localStorage.setItem("observatory-language",lang);}catch{}translate();});
$("gate-form").addEventListener("submit",async e=>{e.preventDefault();const b=$("gate-submit");b.disabled=true;message(11);try{await signInWithEmailAndPassword(auth,$("gate-email").value.trim(),$("gate-password").value);if($("gate-password"))$("gate-password").value="";}catch{message(16);}finally{b.disabled=false;}});
$("gate-reset").addEventListener("click",async()=>{const email=$("gate-email").value.trim();if(!email){$("gate-email").focus();return;}try{await sendPasswordResetEmail(auth,email);}catch{}message(17);});
$("gate-refresh").addEventListener("click",async()=>{const u=auth.currentUser;if(!u)return;try{await reload(u);await u.getIdToken(true);await evaluate(u);}catch{waiting(u,15);}});
$("gate-resend").addEventListener("click",async()=>{try{if(auth.currentUser)await sendEmailVerification(auth.currentUser);message(18);}catch{message(15);}});
$("gate-logout").addEventListener("click",async()=>{try{await signOut(auth);}catch{message(15);}});
translate();$("gate-submit").disabled=false;onAuthStateChanged(auth,u=>void evaluate(u),()=>{if(rendered)lock();else waiting(null,15);});
