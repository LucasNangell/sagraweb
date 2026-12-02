# /arquivo — envio de fotos e arquivos do celular

PWA independente do SAGRA Web, publicado em **https://cgrafsysvm.camara.leg.br/arquivo/**.
Instala no iPhone/iPad (Safari → Compartilhar → Adicionar à Tela de Início) e no Android
(Chrome → Instalar app) e envia arquivos para o servidor **sem alterar os bytes**:
nada de redimensionar, recomprimir ou remover metadados (EXIF, GPS, data).

## Como funciona

- **Serviço próprio** `CGraf-Arquivo` (NSSM), Python 3.10+ **só com biblioteca padrão**
  (`server/arquivo_server.py`), em `127.0.0.1:8060`. Publicar/reiniciar o SAGRA não afeta o serviço.
- **Nginx**: `location ^~ /arquivo/` → `http://127.0.0.1:8060/` (`deploy/nginx/cgrafsysvm-arquivo-locations.conf`).
- **Envio em blocos de 8 MB**: cada bloco é um `PUT` com a posição esperada e o SHA-256
  do bloco (conferido no servidor). Arquivos de qualquer tamanho (até `ARQUIVO_MAX_ARQUIVO_GB`)
  passam pelo limite de corpo do Nginx. Se a rede cair, o app espera e continua do último
  bloco confirmado; se o app for reaberto e o mesmo arquivo escolhido de novo, o envio
  incompleto é retomado (até `ARQUIVO_PARCIAL_HORAS`).
- **Destino**: `dados\uploads\<usuario>\<AAAA-MM-DD>\[<pasta>\]<nome original>`.
  Nome repetido vira `nome (2).ext`; nunca sobrescreve. A data de modificação do arquivo
  é a do aparelho. Cada envio concluído vai para `dados\registro.jsonl` (quem, IP, quando, tamanho).
- **Login próprio**: usuários em `config\usuarios.json` (PBKDF2-SHA256), sessão assinada
  (HMAC) válida por `ARQUIVO_SESSAO_DIAS`. Trocar a senha ou desativar desconecta os aparelhos.
  10 senhas erradas seguidas bloqueiam o IP por 15 min.
- **Android**: depois de instalado, o app aparece em *Compartilhar* da Galeria (Web Share Target).

### Original no iPhone

Pela opção **Escolher Arquivo** (app Arquivos) o iOS entrega o arquivo idêntico.
Pela **Fototeca**, o iOS pode entregar uma cópia convertida (HEIC → JPEG, HEVC → H.264)
conforme os ajustes de formato do aparelho; o app não tem como impedir isso. Por isso o
seletor principal não tem filtro `accept` (é o caso em que o Safari menos converte), e o
tamanho de cada arquivo aparece na fila antes e durante o envio.

## Estrutura

```
arquivo/
  server/arquivo_server.py     servidor HTTP + API + gestão de usuários (CLI)
  web/                         PWA (index.html, app.js, styles.css, sw.js, manifest, ícones)
  config/arquivo.env.example   configuração (copiar para config/arquivo.env no servidor)
  deploy/                      instalador do serviço, include do Nginx, publicação, usuários
  tests/                       pytest (sobe o servidor real numa porta livre)
  tools/gerar_icones.py        regenera os ícones (Pillow, só em DEV)
```

No servidor: `C:\Sistemas CGraf\Arquivo\` com `server\`, `web\`, `deploy\`, `config\`, `dados\`, `logs\`.

## Implantação (primeira vez)

1. **DEV** — copiar para o servidor:
   ```powershell
   powershell -ExecutionPolicy Bypass -File arquivo\deploy\publicar-arquivo.ps1
   ```
2. **Servidor, como Administrador** — instalar e iniciar o serviço (cria `config\arquivo.env`):
   ```powershell
   powershell -ExecutionPolicy Bypass -File "C:\Sistemas CGraf\Arquivo\deploy\instalar-servico-arquivo.ps1" -Start
   ```
3. **Servidor** — criar usuários:
   ```powershell
   & "C:\Sistemas CGraf\Arquivo\deploy\usuario-arquivo.cmd" adicionar joao
   ```
4. **Servidor, como Administrador** — publicar no Nginx (backup + `nginx -t` + reload sem queda):
   ```powershell
   powershell -ExecutionPolicy Bypass -File "C:\Sistemas CGraf\Arquivo\deploy\aplicar-nginx-arquivo.ps1"
   ```
   `-IncluirRedeInterna` também publica em `cgrafsysvm.redecamara.camara.gov.br/arquivo/`.
5. Abrir https://cgrafsysvm.camara.leg.br/arquivo/ no celular e instalar.

## Atualizações

```powershell
powershell -ExecutionPolicy Bypass -File arquivo\deploy\publicar-arquivo.ps1 -Reiniciar
```

Mudou `web/`? Vale na hora (o service worker busca a rede primeiro). Ao mudar a casca do app,
suba `VERSAO` em `web/sw.js` para renovar o cache. Mudou `server/`? Precisa reiniciar
(`-Reiniciar`). Versão do componente: `VERSION` em `server/arquivo_server.py`
(independente da versão do SAGRA no `package.json` da raiz).

## Usuários

No servidor (console local/RDP — pede a senha):

```
usuario-arquivo.cmd listar
usuario-arquivo.cmd adicionar <nome>
usuario-arquivo.cmd senha <nome>          troca a senha e desconecta os aparelhos
usuario-arquivo.cmd testar <nome>         diz se uma senha confere (sem mostrá-la)
usuario-arquivo.cmd desativar <nome>      / ativar / remover
```

Da máquina DEV, remotamente (WinRM não tem console, então o `getpass` não funciona). Use
`--senha-env`: o pipe do PowerShell 5.1 corrompe acentos (ASCII na sessão remota, BOM local).
Troque `adicionar` por `senha` ou `testar` conforme o caso:

```powershell
$s = Read-Host "Senha" -AsSecureString; Invoke-Command -ComputerName cgrafsysvm -ArgumentList ([pscredential]::new('u', $s)).GetNetworkCredential().Password -ScriptBlock { param($p) $env:ARQUIVO_NOVA_SENHA = $p; & "C:\Program Files\Python310\python.exe" "C:\Sistemas CGraf\Arquivo\server\arquivo_server.py" usuario adicionar <nome> --senha-env }
```

## Configuração (`config\arquivo.env`)

| Variável | Padrão | |
|---|---|---|
| `ARQUIVO_PORTA` | 8060 | precisa bater com o `proxy_pass` do Nginx |
| `ARQUIVO_UPLOAD_DIR` | `dados\uploads` | compartilhamento de rede exige `-ServiceCredential` no instalador |
| `ARQUIVO_BLOCO_MB` | 8 | manter abaixo do `client_max_body_size 20m` da location |
| `ARQUIVO_MAX_ARQUIVO_GB` | 20 | maior arquivo aceito |
| `ARQUIVO_ESPACO_MINIMO_GB` | 2 | recusa envios que deixariam o disco com menos que isso |
| `ARQUIVO_SESSAO_DIAS` | 90 | validade do login no aparelho |
| `ARQUIVO_PARCIAL_HORAS` | 72 | prazo para retomar um envio parado |

Logs: `logs\arquivo.log` (rotativo) e `logs\servico-std*.log` (NSSM).

## API (prefixo `/arquivo/api/` no Nginx)

| Método | Rota | |
|---|---|---|
| GET | `health` | sem login |
| POST | `login` | `{usuario, senha}` → `{token, usuario, expira}` |
| GET | `me` | dados da sessão e tamanho do bloco |
| POST | `uploads` | `{nome, tamanho, tipo, modificado, pasta, chave}` → `{id, recebido, bloco}` (retoma se `chave` bater) |
| PUT | `uploads/<id>?offset=N` | corpo = bytes do bloco; `X-Chunk-SHA256` opcional; 409 devolve `recebido` |
| POST | `uploads/<id>/concluir` | move para o destino; idempotente |
| GET / DELETE | `uploads/<id>` | estado / cancelar |
| GET | `recentes` | últimos envios concluídos do usuário |

Todas exceto `health` e `login` exigem `Authorization: Bearer <token>`.

## Testes

```powershell
python -m pytest arquivo/tests -q -p no:cacheprovider --rootdir arquivo -c NUL
```
