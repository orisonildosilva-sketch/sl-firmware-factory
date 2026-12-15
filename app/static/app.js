const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
async function api(url,opts={}){const r=await fetch(url,opts);const d=await r.json().catch(()=>({detail:"Erro inesperado"}));if(!r.ok)throw new Error(d.detail||"Falha na operação");return d}
async function refresh(){const [s,fw,sources,devices]=await Promise.all([api("/api/status"),api("/api/firmware"),api("/api/sources"),api("/api/devices")]);
$("status").textContent="Aplicativo local ativo · banco SQLite operacional";$("firmware-count").textContent=s.firmware_records;$("source-count").textContent=s.source_records;$("device-count").textContent=s.device_records;
$("manufacturers").innerHTML=s.manufacturers.map(n=>'<span class="chip">'+esc(n)+'</span>').join("");
const options='<option value="">Não informado</option>'+s.manufacturers.map(n=>'<option>'+esc(n)+'</option>').join("");$("manufacturer").innerHTML=s.manufacturers.map(n=>'<option>'+esc(n)+'</option>').join("");document.querySelectorAll(".manufacturer-select").forEach(x=>x.innerHTML=options);
$("firmware-rows").innerHTML=fw.length?fw.map(x=>'<tr><td>'+esc(x.manufacturer)+'</td><td>'+esc(x.model)+'<small>'+esc(x.hardware_revision||"Revisão não informada")+'</small></td><td>'+esc(x.version)+'</td><td class="hash" title="'+esc(x.sha256)+'">'+esc(x.sha256.slice(0,16))+'…</td><td><span class="pending">'+esc(x.status)+'</span></td></tr>').join(""):'<tr><td colspan="5">Nenhum firmware cadastrado.</td></tr>';
$("source-list").innerHTML=sources.length?sources.map(x=>'<div class="source"><b>'+esc(x.manufacturer)+' · '+esc(x.name)+'</b><a href="'+esc(x.url)+'" target="_blank" rel="noopener">Abrir fonte oficial</a><small>'+esc(x.notes||x.url)+'</small></div>').join(""):"Nenhuma fonte cadastrada.";
renderDevices(devices)}
function renderDevices(rows){$("device-rows").innerHTML=rows.length?rows.map(x=>'<tr><td class="hash">'+esc(x.mac_address)+'</td><td>'+esc(x.ip_address||"—")+'</td><td>'+esc([x.manufacturer,x.model].filter(Boolean).join(" / ")||x.label||"—")+'</td></tr>').join(""):'<tr><td colspan="3">Nenhum MAC cadastrado.</td></tr>'}
$("scan-button").addEventListener("click",async()=>{const b=$("scan-button"),m=$("scan-message");b.disabled=true;b.textContent="Pesquisando...";m.textContent="Verificando a rede local. Pode levar alguns instantes.";try{const d=await api("/api/network/scan",{method:"POST"});m.textContent="Busca concluída: "+d.count+" dispositivo(s) com MAC identificado(s). Redes: "+d.networks.map(n=>n.cidr).join(", ");$("scan-rows").innerHTML=d.devices.length?d.devices.map(x=>'<tr><td>'+esc(x.ip_address)+'</td><td class="hash">'+esc(x.mac_address)+'</td><td><button type="button" class="small-button" data-mac="'+esc(x.mac_address)+'" data-ip="'+esc(x.ip_address)+'">Cadastrar</button></td></tr>').join(""):'<tr><td colspan="3">Nenhum MAC localizado. Confira se está na mesma VLAN/rede e tente novamente.</td></tr>';$("scan-rows").querySelectorAll("button[data-mac]").forEach(btn=>btn.addEventListener("click",()=>{$("device-form").elements.mac_address.value=btn.dataset.mac;$("device-form").elements.ip_address.value=btn.dataset.ip;$("device-form").scrollIntoView({behavior:"smooth"});})) ;await refresh()}catch(e){m.textContent=e.message;$("scan-rows").innerHTML='<tr><td colspan="3">Não foi possível concluir a busca.</td></tr>'}finally{b.disabled=false;b.textContent="Buscar dispositivos na rede"}});
$("device-form").addEventListener("submit",async e=>{e.preventDefault();const m=$("device-message");try{const d=await api("/api/devices",{method:"POST",body:new FormData(e.target)});m.textContent=d.message+" MAC: "+d.mac_address;m.className="message success";e.target.reset();await refresh()}catch(err){m.textContent=err.message;m.className="message error"}});
$("device-search").addEventListener("input",async e=>{try{renderDevices(await api("/api/devices?q="+encodeURIComponent(e.target.value)))}catch(err){}});
$("firmware-form").addEventListener("submit",async e=>{e.preventDefault();const m=$("firmware-message");m.textContent="Importando e calculando hash...";m.className="message";try{const d=await api("/api/firmware",{method:"POST",body:new FormData(e.target)});m.textContent="Importado. SHA-256: "+d.sha256+" · "+d.status;m.className="message success";e.target.reset();await refresh()}catch(err){m.textContent=err.message;m.className="message error"}});
$("source-form").addEventListener("submit",async e=>{e.preventDefault();const m=$("source-message");try{await api("/api/sources",{method:"POST",body:new FormData(e.target)});m.textContent="Fonte cadastrada.";m.className="message success";e.target.reset();await refresh()}catch(err){m.textContent=err.message;m.className="message error"}});
refresh().catch(e=>{$("status").textContent="Falha ao iniciar: "+e.message});
async function checkForUpdates(showMessage=true){
 const button=$("update-button"), message=$("update-message");
 if(button){button.disabled=true;button.textContent="Verificando..."}
 try{
  const d=await api("/api/updates/check");
  if(d.update_available){
   message.textContent="Nova versão "+d.latest_version+" disponível. "+(d.release_notes||"");
   message.className="update-message update-ready";
   if(button){button.textContent="Baixar e instalar "+d.latest_version;button.disabled=false;button.onclick=installUpdate}
  }else{
   message.textContent=d.published?"Seu programa já está atualizado (versão "+d.current_version+").":"Versão "+d.current_version+" instalada. Nenhuma atualização publicada no momento.";
   message.className="update-message";
   if(button){button.textContent="Verificar atualizações";button.disabled=false;button.onclick=()=>checkForUpdates(true)}
  }
 }catch(e){
  if(showMessage)message.textContent="Não foi possível verificar atualizações: "+e.message;
  if(button){button.textContent="Tentar novamente";button.disabled=false;button.onclick=()=>checkForUpdates(true)}
 }
}
async function installUpdate(){
 const button=$("update-button"), message=$("update-message");
 button.disabled=true;button.textContent="Baixando e validando...";
 try{
  const d=await api("/api/updates/install",{method:"POST"});
  message.textContent=d.message;
  button.textContent="Instalando...";
 }catch(e){
  message.textContent="Atualização não instalada: "+e.message;
  button.textContent="Tentar novamente";button.disabled=false;button.onclick=()=>checkForUpdates(true);
 }
}
$("update-button")?.addEventListener("click",()=>checkForUpdates(true));
checkForUpdates(false);


document.querySelectorAll(".nav-item[data-page]").forEach(btn=>btn.addEventListener("click",()=>{
 document.querySelectorAll(".nav-item").forEach(x=>x.classList.toggle("active",x===btn));
 document.querySelectorAll(".page-view").forEach(x=>x.classList.toggle("active",x.id===btn.dataset.page));
}));
$("discover-button")?.addEventListener("click",async()=>{
 const b=$("discover-button"),m=$("discover-message");b.disabled=true;b.textContent="DESCOBRINDO...";
 m.textContent="Consultando a rede. Aguarde...";
 $("discovery-rows").innerHTML='<tr><td colspan="3">Varredura em andamento...</td></tr>';
 try{
  const f=new FormData();f.append("target",$("network-target").value.trim());
  const d=await api("/api/network/discover",{method:"POST",body:f});
  $("network-count").textContent=d.networks.length;$("host-count").textContent=d.count;$("mac-count").textContent=d.mac_count;
  $("discovered-networks").innerHTML=d.networks.map(n=>'<span class="network-chip">'+esc(n.cidr)+' · '+esc(n.interface)+'</span>').join("")||"Nenhuma faixa detectada.";
  $("discovery-rows").innerHTML=d.devices.length?d.devices.map(x=>'<tr><td>'+esc(x.ip_address)+'</td><td class="hash">'+esc(x.mac_address||"Não identificado")+'</td><td>'+(x.mac_address?"MAC localizado":"Host ativo")+'</td></tr>').join(""):'<tr><td colspan="3">Nenhum host identificado nesta faixa.</td></tr>';
  m.textContent="Concluído · "+d.method+" · "+d.count+" host(s), "+d.mac_count+" MAC(s)."+(d.nmap_available?"":" Nmap não encontrado; método alternativo do Windows utilizado.");
 }catch(e){m.textContent=e.message;$("discovery-rows").innerHTML='<tr><td colspan="3">Falha na descoberta.</td></tr>'}
 finally{b.disabled=false;b.textContent="INICIAR DESCOBERTA"}
});


async function runConnector(formId,endpoint,messageId){
 const form=$(formId),message=$(messageId),button=form.querySelector("button");
 form.addEventListener("submit",async e=>{
  e.preventDefault();button.disabled=true;message.textContent="Consultando...";
  try{
   const d=await api(endpoint,{method:"POST",body:new FormData(form)});
   message.textContent="Concluído: "+d.count+" registro(s). "+(d.note||"");
   const rows=d.devices||[];
   $("connector-results").innerHTML='<h3>'+esc(d.connector||"Resultado")+'</h3><table><thead><tr><th>IP</th><th>MAC</th><th>Hostname / Modelo</th><th>VLAN / Porta</th><th>Origem</th></tr></thead><tbody>'+
    (rows.length?rows.map(x=>'<tr><td>'+esc(x.ip_address||"—")+'</td><td class="hash">'+esc(x.mac_address||"—")+'</td><td>'+esc(x.hostname||x.model||"—")+'</td><td>'+esc([x.vlan,x.port].filter(Boolean).join(" / ")||"—")+'</td><td>'+esc(x.source||d.connector)+'</td></tr>').join(""):'<tr><td colspan="5">A consulta respondeu, mas não retornou dispositivos nesta tabela.</td></tr>')+'</tbody></table>';
  }catch(err){message.textContent=err.message}
  finally{button.disabled=false}
 });
}
runConnector("mikrotik-form","/api/network/mikrotik","mikrotik-message");
runConnector("snmp-form","/api/network/snmp","snmp-message");
runConnector("zabbix-form","/api/network/zabbix","zabbix-message");


const oltForm=$("olt-form");
oltForm?.addEventListener("submit",async e=>{
 e.preventDefault();
 const button=oltForm.querySelector("button"),message=$("olt-message"),panel=$("olt-results");
 button.disabled=true;button.textContent="CONSULTANDO OLT...";
 message.textContent="Consulta SNMP somente leitura em andamento.";
 panel.innerHTML="<h2>Resultado do inventário</h2><p class='muted'>Consultando...</p>";
 try{
  const d=await api("/api/olts/inventory",{method:"POST",body:new FormData(oltForm)});
  const ident=d.identity||{};
  const escRows=rows=>rows?.length?rows.map(x=>"<tr><td class='hash'>"+esc(x.oid)+"</td><td>"+esc(x.value)+"</td></tr>").join(""):"<tr><td colspan='2'>Não informado pela OLT.</td></tr>";
  panel.innerHTML="<h2>"+esc(d.vendor)+" "+esc(d.model_selected)+" · "+esc(d.host)+"</h2><p class='muted'>Inventário salvo automaticamente · ID local #"+esc(d.asset_id)+" · Fabricante detectado: "+esc(d.detected_vendor)+(d.vendor_match===false?" · ATENÇÃO: fabricante selecionado diverge da identificação SNMP.":"")+"</p><div class='olt-summary'><div><b>"+esc(ident.name||"—")+"</b><span>Nome do equipamento</span></div><div><b>"+esc(d.counts.interfaces)+"</b><span>Interfaces</span></div><div><b>"+esc(d.counts.physical_entities)+"</b><span>Componentes físicos</span></div></div><p>"+esc(ident.description||"Descrição não retornada")+"</p><p class='muted'>Object ID: "+esc(ident.object_id||"—")+" · Uptime: "+esc(ident.uptime||"—")+"</p><h3>Interfaces</h3><div class='table-wrap'><table><thead><tr><th>OID</th><th>Valor</th></tr></thead><tbody>"+escRows(d.interfaces)+"</tbody></table></div><h3>Componentes físicos</h3><div class='table-wrap'><table><thead><tr><th>OID</th><th>Descrição</th></tr></thead><tbody>"+escRows(d.physical_entities)+"</tbody></table></div><h3>Limitações desta leitura</h3><ul>"+d.limitations.map(x=>"<li>"+esc(x)+"</li>").join("")+"</ul>";
  message.textContent="Leitura concluída. Nenhuma configuração foi alterada.";
 }catch(err){message.textContent=err.message;panel.innerHTML="<h2>Resultado do inventário</h2><p class='message error'>"+esc(err.message)+"</p>"}
 finally{button.disabled=false;button.textContent="Ler inventário da OLT"}
});


// Persistent OLT / ONU asset registry
async function loadAssetRegistry(){
 const [olts,onus,audit]=await Promise.all([api("/api/assets/olts"),api("/api/assets/onus"),api("/api/assets/audit?limit=50")]);
 const select=$("asset-onu-olt");
 const selected=select.value;
 select.innerHTML='<option value="">Selecione a OLT</option>'+olts.map(o=>'<option value="'+o.id+'">'+esc(o.name)+' · '+esc(o.management_ip)+'</option>').join("");
 if(olts.some(o=>String(o.id)===selected))select.value=selected;
 $("asset-olt-rows").innerHTML=olts.length?olts.map(o=>'<tr><td>'+esc(o.name)+'</td><td>'+esc(o.vendor)+' / '+esc(o.model)+'</td><td class="hash">'+esc(o.management_ip)+'</td><td>'+esc(o.pop||"—")+'</td><td>'+esc(o.firmware_version||"—")+'</td><td>'+esc(o.onu_count)+'</td></tr>').join(""):'<tr><td colspan="6">Nenhuma OLT cadastrada.</td></tr>';
 $("asset-onu-rows").innerHTML=onus.length?onus.map(n=>'<tr><td class="hash">'+esc(n.id)+'</td><td class="hash">'+esc(n.serial_number)+'</td><td>'+esc(n.olt_name)+'</td><td>'+esc(n.model||"—")+'</td><td>'+esc(n.pon_port||"—")+'</td><td class="hash">'+esc(n.mac_address||"—")+'</td><td>'+esc(n.status)+'</td><td>'+esc(n.rx_power_dbm||"—")+'</td><td>'+esc(n.customer_ref||"—")+'</td></tr>').join(""):'<tr><td colspan="8">Nenhuma ONU cadastrada.</td></tr>';
 $("asset-audit-rows").innerHTML=audit.length?audit.map(a=>'<tr><td>'+esc(a.created_at)+'</td><td>'+esc(a.action)+'</td><td>'+esc(a.asset_type)+'</td><td>'+esc(a.summary)+'</td></tr>').join(""):'<tr><td colspan="4">Sem registros.</td></tr>';
}
$("asset-olt-form")?.addEventListener("submit",async e=>{
 e.preventDefault();const msg=$("asset-olt-message"),button=e.target.querySelector("button");button.disabled=true;msg.textContent="Salvando OLT...";
 try{const d=await api("/api/assets/olts",{method:"POST",body:new FormData(e.target)});msg.textContent=d.message;msg.className="message success";e.target.reset();await loadAssetRegistry()}
 catch(err){msg.textContent=err.message;msg.className="message error"}finally{button.disabled=false}
});
$("asset-onu-form")?.addEventListener("submit",async e=>{
 e.preventDefault();const msg=$("asset-onu-message"),button=e.target.querySelector("button");button.disabled=true;msg.textContent="Salvando ONU/ONT...";
 try{const d=await api("/api/assets/onus",{method:"POST",body:new FormData(e.target)});msg.textContent=d.message;msg.className="message success";e.target.reset();await loadAssetRegistry()}
 catch(err){msg.textContent=err.message;msg.className="message error"}finally{button.disabled=false}
});
$("asset-refresh")?.addEventListener("click",()=>loadAssetRegistry().catch(e=>alert(e.message)));
loadAssetRegistry().catch(e=>console.warn("Inventário de ativos:",e.message));


// Firmware management screens: catalog, FTP profiles and dry-run tasks.
async function loadFirmwareManagement(){
 const [firmwares,profiles,tasks]=await Promise.all([
  api("/api/firmware-management/firmwares"),
  api("/api/firmware-management/ftp-profiles"),
  api("/api/firmware-management/tasks")
 ]);
 $("managed-firmware-rows").innerHTML=firmwares.length?firmwares.map(f=>'<tr><td>'+f.id+'</td><td>'+esc(f.vendor)+'</td><td>'+esc(f.model)+'<small>'+esc(f.hardware_revision||"Revisão não informada")+'</small></td><td>'+esc(f.version)+'</td><td>'+esc(f.file_name)+'</td><td class="hash" title="'+esc(f.sha256)+'">'+esc(f.sha256.slice(0,18))+'…</td><td>'+esc(f.validation_status)+'</td></tr>').join(""):'<tr><td colspan="7">Nenhum firmware no catálogo.</td></tr>';
 $("task-firmware").innerHTML='<option value="">Selecione firmware</option>'+firmwares.map(f=>'<option value="'+f.id+'">'+esc(f.vendor+' '+f.model+' · '+f.version+' · #'+f.id)+'</option>').join("");
 $("ftp-profile-rows").innerHTML=profiles.length?profiles.map(p=>'<tr><td>'+esc(p.name)+'</td><td>'+esc(p.host)+'</td><td>'+p.port+'</td><td>'+esc(p.username)+'</td><td>'+esc(p.remote_dir)+'</td><td><button type="button" class="small-button" data-ftp-test="'+p.id+'">Testar</button></td></tr>').join(""):'<tr><td colspan="6">Nenhum perfil FTP.</td></tr>';
 $("task-ftp").innerHTML='<option value="0">Sem perfil selecionado</option>'+profiles.map(p=>'<option value="'+p.id+'">'+esc(p.name+' · '+p.host)+'</option>').join("");
 $("firmware-task-rows").innerHTML=tasks.length?tasks.map(t=>'<tr><td>'+t.id+'</td><td>'+esc(t.name)+'</td><td>'+esc(t.vendor+' '+t.model)+'</td><td>'+esc(t.version)+'</td><td>'+esc(t.target_scope+': '+t.target_ids)+'</td><td>'+esc(t.status)+'</td><td>'+esc(t.execution_mode)+'</td></tr>').join(""):'<tr><td colspan="7">Nenhuma tarefa criada.</td></tr>';
}
$("managed-firmware-form")?.addEventListener("submit",async e=>{
 e.preventDefault();const msg=$("managed-firmware-message"),button=e.target.querySelector("button");
 button.disabled=true;msg.textContent="Enviando arquivo e calculando SHA-256...";
 try{const d=await api("/api/firmware-management/firmwares",{method:"POST",body:new FormData(e.target)});msg.textContent=d.message+" SHA-256: "+d.sha256;msg.className="message success";e.target.reset();await loadFirmwareManagement()}
 catch(err){msg.textContent=err.message;msg.className="message error"}finally{button.disabled=false}
});
$("ftp-profile-form")?.addEventListener("submit",async e=>{
 e.preventDefault();const msg=$("ftp-profile-message"),button=e.target.querySelector("button");
 button.disabled=true;
 try{const d=await api("/api/firmware-management/ftp-profiles",{method:"POST",body:new FormData(e.target)});msg.textContent=d.message;msg.className="message success";e.target.reset();e.target.elements.port.value="21";e.target.elements.remote_dir.value="/";await loadFirmwareManagement()}
 catch(err){msg.textContent=err.message;msg.className="message error"}finally{button.disabled=false}
});
$("ftp-profile-rows")?.addEventListener("click",async e=>{
 const button=e.target.closest("button[data-ftp-test]");if(!button)return;
 const password=window.prompt("Digite a senha FTP para este teste. Ela não será salva:");
 if(password===null)return;
 const form=new FormData();form.append("password",password);
 button.disabled=true;$("ftp-test-message").textContent="Testando conexão FTP...";
 try{const d=await api("/api/firmware-management/ftp-profiles/"+button.dataset.ftpTest+"/test",{method:"POST",body:form});$("ftp-test-message").textContent=d.message+" · "+d.host+" · "+d.remote_dir;$("ftp-test-message").className="message success"}
 catch(err){$("ftp-test-message").textContent=err.message;$("ftp-test-message").className="message error"}finally{button.disabled=false}
});
$("firmware-task-form")?.addEventListener("submit",async e=>{
 e.preventDefault();const msg=$("firmware-task-message"),button=e.target.querySelector("button");
 button.disabled=true;msg.textContent="Validando arquivo, modelo e revisão...";
 try{const d=await api("/api/firmware-management/tasks",{method:"POST",body:new FormData(e.target)});msg.textContent=d.message;msg.className="message success";e.target.reset();await loadFirmwareManagement()}
 catch(err){msg.textContent=err.message;msg.className="message error"}finally{button.disabled=false}
});
loadFirmwareManagement().catch(e=>console.warn("Gestão de firmware:",e.message));
