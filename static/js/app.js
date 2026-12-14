/* SenePredict – amorçage : connexion, menu, démarrage */
async function doLogin(){try{ME=await api('login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:$('#lu').value,password:$('#lp').value})});start()}catch(e){$('#le').textContent=e.message}}
async function logout(){await api('logout',{method:'POST'}).catch(()=>{});stopLive();showLogin()}
async function start(){$('#login').hidden=true;$('#app').hidden=false;$('#lp').value='';TH=(await api('settings')).seuils;RP=(await api('settings/risk')).parametres;F=await api('filters');$('#who').innerHTML='<b>'+esc(ME.username)+'</b> · '+esc(ME.role);
 const M=[...MENU];if(ME.role=='admin')M.push(['Administration',[['admin','Administration']]]);
 $('#menu').innerHTML=M.map(([g,it])=>`<h4>${g}</h4>`+it.map(([k,l])=>`<a class="nav" data-k="${k}" onclick="go('${k}')"><svg viewBox="0 0 24 24">${ICON[k]}</svg>${l}</a>`).join('')).join('');go(page)}
api('me').then(u=>{ME=u;start()}).catch(()=>showLogin());
