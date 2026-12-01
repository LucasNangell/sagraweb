const token = location.hash.slice(1) || sessionStorage.getItem('sagra-deploy-token') || '';
if (token) sessionStorage.setItem('sagra-deploy-token', token);
history.replaceState(null, '', location.pathname);
const output = document.querySelector('#output');
const statusLabel = document.querySelector('#status');
const deploy = document.querySelector('#deploy');
const publish = document.querySelector('#publish');
const dialog = document.querySelector('#confirm');
let lastContent = '';
let pending = false;
const headers = {'X-Sagra-Token': token};

async function refresh() {
  try {
    const response = await fetch('/api/status', {headers, cache: 'no-store'});
    if (!response.ok) throw new Error('Sessão inválida. Abra novamente o console.');
    const state = await response.json();
    deploy.disabled = publish.disabled = state.running || pending;
    statusLabel.className = 'status ' + (state.running ? 'running' : state.exit_code === 0 ? 'success' : state.exit_code === null ? '' : 'failed');
    statusLabel.textContent = state.running ? '●  EM EXECUÇÃO' : state.exit_code === 0 ? '●  CONCLUÍDO' : state.exit_code === null ? '●  AGUARDANDO' : '●  FALHOU';
    if (state.lines.length) {
      const text = state.lines.join('\n');
      if (text !== lastContent) {
        const stick = output.scrollHeight - output.scrollTop - output.clientHeight < 60;
        output.textContent = text;
        if (stick) output.scrollTop = output.scrollHeight;
        lastContent = text;
      }
    }
  } catch (err) {
    statusLabel.textContent = '●  DESCONECTADO';
    statusLabel.className = 'status failed';
    deploy.disabled = publish.disabled = true;
  }
}
async function start(payload) {
  pending = true;
  deploy.disabled = publish.disabled = true;
  try {
    const response = await fetch('/api/start', {method: 'POST', headers: {...headers, 'Content-Type': 'application/json'}, body: JSON.stringify(payload)});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Não foi possível iniciar.');
    output.textContent = 'Iniciando operação…';
    lastContent = '';
  } catch (error) { output.textContent = error.message; }
  finally { pending = false; await refresh(); }
}
deploy.addEventListener('click', () => start({kind:'deploy', worker:document.querySelector('#worker').checked, folder:document.querySelector('#folder').checked}));
publish.addEventListener('click', () => {
  const apiSelected = document.querySelector('.checks input[value="api"]').checked;
  document.querySelector('#confirm-message').textContent = apiSelected
    ? 'A release mais recente será ativada com troca sem queda (ponte + Nginx); se não for possível, a API fica indisponível por cerca de 30 s. Os serviços selecionados serão reiniciados.'
    : 'A release mais recente será ativada sem reiniciar a API. O processo atual continuará com o código anterior; o frontend e outros serviços poderão ficar incompatíveis. A saúde da nova API e o rollback automático não serão verificados.';
  dialog.showModal();
});
dialog.addEventListener('close', () => {
  if (dialog.returnValue !== 'confirm') return;
  const password = document.querySelector('#password');
  const payload = {kind:'publish', services:[...document.querySelectorAll('.checks input:checked')].map(el => el.value), republish:document.querySelector('#republish').checked, user:document.querySelector('#user').value.trim(), password:password.value};
  password.value = '';
  start(payload);
});
refresh();
setInterval(refresh, 1500);
