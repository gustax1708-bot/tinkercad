# CUIDA+ | Monitoramento remoto

Projeto integrado de firmware ESP32, simulação Wokwi, API Python e dashboard web. Este é o README único do repositório; instruções de interface, hardware, firmware, execução e testes ficam centralizadas aqui.

## Componentes

- ESP32 DOIT DevKit v1 como microcontrolador principal.
- Sensor MAX30102 para frequência cardíaca e SpO2.
- Sensor MAX30205 para temperatura de contato.
- MPU6050 para aceleração, rotação nos eixos X/Y/Z e sinalização experimental de possível queda.
- MAX17048 como monitor de carga e tensão da bateria.
- Botão de pânico ligado ao GPIO27.
- Monitor serial para diagnóstico do firmware.

Na simulação Wokwi, altere `rotationX`, `rotationY` e `rotationZ` no MPU6050
para testar o giroscópio. Os eixos aparecem no painel em graus por segundo; a
telemetria é enviada em intervalos de 10 segundos.

- API Python com SQLite local em `CURA/readings.sqlite3` ou PostgreSQL via `DATABASE_URL`.
- Dashboard responsivo em HTML, CSS e JavaScript, com página inicial em `docs/pages/index.html` e recursos em `docs/`.

## Páginas do dashboard

As páginas compartilham uma navegação fixa que conecta a Home, Medicamentos, Perfil, Login, Hardware, Firmware, Documentação e Bancada:

- `docs/pages/index.html`: página inicial com telemetria, estado dos sensores e histórico.
- `docs/pages/hardware.html`: componentes, ligações e diagnóstico da API.
- `docs/pages/firmware.html`: código, dependências e informações do firmware.
- `docs/pages/docs.html`: fluxo de operação e endpoints da API.
- `docs/pages/workbench.html`: resumo da bancada Wokwi.
- `docs/pages/privacy.html` e `docs/pages/terms.html`: rascunhos informativos que precisam de revisão antes de uso real.
- `docs/404.html`: página personalizada para endereços não encontrados.
- `docs/pages/medications.html`: cadastro local de medicamentos, doses e horários com lembretes no navegador.
- `docs/pages/login.html` e `docs/pages/profile.html`: telas demonstrativas de login e perfil, sem autenticação de servidor.

O botão flutuante de acessibilidade permite alternar tema claro/escuro, alto contraste, texto ampliado e movimento reduzido. Os dados de perfil e medicamentos ficam no armazenamento local do navegador. Os lembretes só funcionam enquanto a página estiver aberta; notificações do sistema dependem da permissão do navegador. As páginas publicadas incluem metadados para busca e compartilhamento, favicon, `robots.txt` e `sitemap.xml`. Não há analytics configurado; o aviso de privacidade informa o uso de armazenamento local. Os formulários de perfil e medicamentos são locais, sem envio a um servidor, portanto não há endpoint público que receba spam. A imagem `Cura+.png` na raiz do repositório não faz parte dos arquivos publicados pelo GitHub Pages.

O dashboard também pode ser instalado como PWA em navegadores móveis compatíveis. No Android, use a opção **Instalar** quando aparecer ou o menu do navegador; no iPhone/iPad, abra no Safari e use **Compartilhar → Adicionar à Tela de Início**. A instalação depende de HTTPS (ou `localhost`) e do suporte da versão do navegador; nenhum site consegue forçar a instalação em todos os aparelhos. O service worker mantém apenas páginas e recursos públicos permitidos no cache e ignora `/api/`, `/admin/` e respostas marcadas como privadas ou `no-store`.

O acesso ao perfil e a ação de entrar/sair ficam nos ícones do canto superior direito. O rodapé da navegação identifica a conta ativa, e a saudação exibe o nome do usuário conectado.

## Iniciar site e API

O modo local pode ser usado em cada computador separadamente, inclusive no computador da escola: obtenha uma cópia deste repositório nesse computador, instale Python 3 e execute o launcher. O dashboard e a API usam apenas a biblioteca padrão do Python, sem instalação de pacotes adicionais.

### Passo a passo para outro colaborador

1. Aceite o convite de colaborador enviado pelo GitHub e entre na conta autorizada. Se o repositório estiver privado, essa autorização é necessária para cloná-lo.
2. Instale Python 3 e Git for Windows. Para conferir o Python, abra o PowerShell e execute:

   ```powershell
   py -3 --version
   ```

3. Baixe a versão mais recente da branch `main`. No PowerShell, escolha uma pasta de destino e execute:

   ```powershell
   cd $HOME\Documents
   git clone https://github.com/gustax1708-bot/tinkercad.git
   cd tinkercad
   ```

   Se o projeto já estiver nesse computador, atualize a cópia existente em vez de cloná-la novamente:

   ```powershell
   cd CAMINHO\PARA\tinkercad
   git switch main
   git pull origin main
   ```

4. Na pasta `tinkercad`, inicie o dashboard, a API e o banco SQLite:

   ```powershell
   py -3 tools/dev_services.py
   ```

   Mantenha esse terminal aberto e acesse `http://localhost:8080/` no navegador. O banco `CURA/readings.sqlite3` será criado localmente; os dados dessa máquina não são compartilhados com os outros colaboradores.

5. Para confirmar a API e o site, abra um segundo PowerShell, entre na pasta `tinkercad` e execute:

   ```powershell
   py -3 tools/dev_services.py --check
   ```

   O resultado esperado é `API: online` e `Site: online`. Para encerrar os serviços, volte ao terminal do launcher e pressione `Ctrl+C`.

Se as portas padrão estiverem ocupadas, use portas alternativas no mesmo terminal antes de iniciar:

```powershell
$env:SITE_PORT = "18080"
$env:API_PORT = "18000"
py -3 tools/dev_services.py
```

Nesse caso, abra `http://localhost:18080/`. O comando de verificação `--check` deve ser executado no terminal onde essas variáveis foram definidas.

Para apenas abrir o dashboard e testar a API com dados simulados, não é necessário instalar PlatformIO, Wokwi, Docker ou dependências Python adicionais. Para também compilar ou simular o firmware, instale o VS Code com as extensões **PlatformIO IDE** e **Wokwi**. O Wokwi usa um relay local acessível pelo **Private IoT Gateway**; o relay encaminha a telemetria ao endpoint existente do Render por HTTPS. O dashboard do GitHub Pages consulta os dados a cada 10 segundos. A API publicada não precisa ser alterada.

No VS Code, abra a pasta do repositório e execute a tarefa **Iniciar CUIDA+ local**. Ou abra um terminal na pasta do projeto e execute:

```bash
# Windows
py -3 tools/dev_services.py

# Linux/macOS
python3 tools/dev_services.py
```

O launcher inicia ou reutiliza o dashboard e a API naquele computador. No terminal, ele mostra o link do painel local; esse endereço abre o dashboard ligado à API e ao banco SQLite locais:

| Serviço | Endereço | Uso |
| --- | --- | --- |
| Dashboard | `http://localhost:8080/` | Acesso local |
| API HTTP | `http://localhost:8000` | Dashboard e desenvolvimento local |

Para que o painel local mostre os dados de um Wokwi executado neste computador, selecione `CURA/wokwi.local.toml`, compile o ambiente `wokwi` e inicie o simulador com o **Private IoT Gateway** ativo. O site publicado continua usando sua configuração Render e não é alterado por esse modo local.

O dashboard usa HTTP local e encaminha `/api/v1/health`, `/api/v1/latest`, `/api/v1/history` e as ações de alerta para a API.
O banco SQLite fica em `CURA/readings.sqlite3` e mantém as leituras e alertas entre reinicializações do serviço nesse computador. Para iniciar sem conflito caso as portas padrão já estejam em uso, configure portas alternativas antes de executar:

Quando `tools/dev_services.py` inicia a API local em `127.0.0.1` sem nenhuma configuração administrativa, ele gera uma conta temporária exclusiva daquele processo e mostra usuário e senha no terminal. Use esses dados em `http://localhost:8080/admin/`. A senha aleatória existe apenas na memória durante a execução, muda ao reiniciar o launcher e não é salva em arquivo. Esse atalho é restrito ao loopback: se `API_HOST` estiver configurado para outro endereço, a API continua exigindo credenciais e segredos explícitos.

Para usar uma conta local persistente entre reinicializações, gere um hash com `py -3 CURA\api.py --hash-admin-password`, informe e confirme a senha sem que ela apareça no terminal e configure as três variáveis abaixo. Gere um segredo de sessão aleatório diferente da senha:

```powershell
$env:ADMIN_USERNAME = "admin"
$env:ADMIN_PASSWORD_HASH = "<hash-gerado>"
$sessionBytes = New-Object byte[] 32
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($sessionBytes)
$env:ADMIN_SESSION_SECRET = [BitConverter]::ToString($sessionBytes).Replace("-", "").ToLowerInvariant()
py -3 tools/dev_services.py
```

Na implantação do Render, configure `ADMIN_USERNAME`, `ADMIN_PASSWORD_HASH` e `ADMIN_SESSION_SECRET` em **Environment** e entre em `https://gustax1708-bot.github.io/tinkercad/admin/`. O servidor guarda apenas um hash PBKDF2-HMAC-SHA256 com salt aleatório; nunca configure a senha em texto puro. Nunca inclua credenciais no código publicado.

```powershell
$env:SITE_PORT = "18080"
$env:API_PORT = "18000"
py -3 tools/dev_services.py
```

Nesse exemplo, abra `http://localhost:18080/`. Para encerrar, pressione `Ctrl+C` no terminal do launcher. O banco continua salvo localmente.

Confirme que ambos os serviços estão respondendo com `py -3 tools/dev_services.py --check`. A verificação mostra a API como online somente se o endpoint de saúde confirmar que o SQLite está acessível.

## Publicar o dashboard na internet

O GitHub Actions publica automaticamente os arquivos estáticos de `docs/` no GitHub Pages a cada atualização enviada para `main`. Para ativar a publicação, no GitHub abra **Settings → Pages** e selecione **GitHub Actions** em **Build and deployment → Source**. Depois, acompanhe a execução em **Actions**. O endereço do site é `https://gustax1708-bot.github.io/tinkercad/`; a página inicial encaminha para o dashboard.

Após a publicação, qualquer pessoa com o endereço pode abrir a versão mais recente em computadores diferentes. Uma atualização aparece depois que o workflow de publicação termina.

O Pages hospeda apenas o frontend estático. Para uma implantação gratuita de demonstração, a API pode rodar no Render Free e usar PostgreSQL do Neon Free; o arquivo `render.yaml` configura o serviço e a variável privada `DATABASE_URL`. Crie primeiro um banco PostgreSQL no Neon e depois conecte sua connection string como `DATABASE_URL` ao serviço do Render durante a criação do Blueprint. A API usa SQLite local quando `DATABASE_URL` não está definida e PostgreSQL quando ela está definida. O banco Neon mantém os dados fora do sistema de arquivos temporário do Render.

O Render instala as dependências Python a partir de `CURA/requirements.lock` com verificação de hashes, para obter as mesmas versões resolvidas. `CURA/requirements.txt` continua sendo a lista de dependências diretas. Depois de alterar essa lista, atualize o lockfile com `pip-tools`:

```powershell
py -3 -m pip install pip-tools
py -3 -m piptools compile --generate-hashes --no-strip-extras --output-file CURA\requirements.lock CURA\requirements.txt
```

Para atualizar intencionalmente todas as versões fixadas, acrescente `--upgrade` ao comando.

Passo a passo:

1. No Neon, crie um projeto PostgreSQL no plano gratuito e copie a connection string com SSL. Mantenha-a privada.
2. Envie as alterações do repositório para o GitHub.
3. Antes do deploy, gere o hash da senha com `py -3 CURA\api.py --hash-admin-password` e guarde apenas o hash. No Render, escolha **New → Blueprint**, conecte este repositório e confirme o serviço `cuida-plus-api` no plano **Free**. Quando solicitado, configure `DATABASE_URL` com a connection string do Neon e defina `ADMIN_USERNAME` e `ADMIN_PASSWORD_HASH` como variáveis privadas. O Blueprint gera `DEVICE_TOKEN` e `ADMIN_SESSION_SECRET`; mantenha os valores privados.
4. Depois do deploy, abra `https://cura-plus-api.onrender.com/api/v1/health`. O esperado é `{"status":"ok","database":"ok"}`. Caso o Render atribua outro endereço, atualize a URL padrão em `docs/assets/js/api.js` para esse endereço e envie a alteração para o GitHub.
5. Aguarde o workflow do GitHub Pages terminar e abra o painel publicado.

No plano gratuito, a API do Render pode suspender após inatividade e demorar para responder quando iniciar novamente. Os serviços gratuitos têm limites de uso que podem mudar; confira os planos e limites atuais do [Render](https://render.com/docs/free) e do [Neon](https://neon.com/pricing). `GET /api/v1/latest` e `GET /api/v1/history` permanecem públicos para que o site continue exibindo a telemetria. O login de `/admin/` usa a conta configurada no servidor; logs e ações de alerta exigem uma sessão assinada, com validade de oito horas. A tela administrativa não aparece na navegação do site e solicita aos robôs que não a indexem; o endereço não substitui autenticação. Tentativas de login e erros da API são registrados no banco e consultáveis em `/admin/`; o usuário recebe mensagens resumidas, enquanto os detalhes técnicos ficam no registro administrativo. O limite de tentativas é mantido em memória pelo processo e reinicia junto com a API. A rota de saúde permanece pública para monitoramento, e o `DEVICE_TOKEN` é exclusivo para gravações da pulseira. O perfil, preferências e medicamentos são armazenados no navegador de cada dispositivo e não são sincronizados entre máquinas.

Para compatibilidade com serviços Render já configurados, a API também aceita `ADMIN_USER` no lugar de `ADMIN_USERNAME` e `ADMIN_TOKEN` como alternativa a `ADMIN_SESSION_SECRET`. Prefira configurar um novo `ADMIN_SESSION_SECRET` aleatório no Render: ele tem precedência e evita reutilizar a antiga chave administrativa.

Se o serviço Render já tiver a variável `ADMIN_PASSWORD`, você pode manter exatamente a mesma senha de acesso: execute `py -3 CURA\api.py --hash-admin-password` localmente e digite a senha atual do Render nas duas solicitações (ela não aparece no terminal). Depois, substitua `ADMIN_PASSWORD` por `ADMIN_PASSWORD_HASH` no Render e cole somente o hash gerado. Isso não troca a senha usada no login; troca apenas o valor armazenado na configuração do servidor. A API recusa deliberadamente senhas em texto puro, e não consegue alterar as variáveis do Render por conta própria. Não compartilhe sua senha nem o hash no chat ou no repositório.

Para conectar uma placa física, copie `DEVICE_TOKEN` da área **Environment** do Render para `DEVICE_API_TOKEN` em `CURA/include/secrets.h`. Configure `DEVICE_API_URL` com `https://<endereco-do-servico>/api/v1/readings` e `DEVICE_API_ROOT_CA` com a CA raiz confiável do certificado desse serviço. O exemplo já inclui a raiz usada pelo domínio `cura-plus-api.onrender.com`. O firmware valida a cadeia TLS e o hostname antes de enviar o token e a telemetria; também exige o relógio sincronizado por NTP. Se HTTPS, CA ou horário não estiverem válidos, a transmissão é bloqueada.

Por padrão, cada computador executa sua própria cópia do dashboard, API e banco SQLite, e a API escuta apenas em `127.0.0.1`. O **Private IoT Gateway** do Wokwi consegue alcançar o serviço local sem expor a API na rede. A configuração de rede abaixo é somente para desenvolvimento e administração; não use a API HTTP local para enviar telemetria real de uma pulseira. O firmware físico envia os dados ao endpoint HTTPS do Render:

```powershell
# Gere o hash da senha com "py -3 CURA\api.py --hash-admin-password" e cole-o
# em ADMIN_PASSWORD_HASH abaixo; o comando não exibe nem persiste a senha.
# Gere tokens aleatórios distintos e mantenha-os privados.
$bytes = New-Object byte[] 32
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$token = [BitConverter]::ToString($bytes).Replace("-", "").ToLowerInvariant()
$token
$adminSessionBytes = New-Object byte[] 32
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($adminSessionBytes)
$adminSessionSecret = [BitConverter]::ToString($adminSessionBytes).Replace("-", "").ToLowerInvariant()

# DEVICE_TOKEN é usado pelo firmware; os dados administrativos ficam no servidor.
$env:API_HOST = "0.0.0.0"
$env:DEVICE_TOKEN = $token
$env:ADMIN_USERNAME = "operador"
$env:ADMIN_PASSWORD_HASH = "<cole-aqui-o-hash-gerado>"
$env:ADMIN_SESSION_SECRET = $adminSessionSecret
py -3 tools/dev_services.py
```

O modo de API local em `0.0.0.0` serve para desenvolvimento e simulação na rede privada; não envie por HTTP leituras reais nem `DEVICE_TOKEN` nessa conexão. Para uma pulseira física, use o endpoint HTTPS do Render com a CA raiz configurada em `DEVICE_API_ROOT_CA`. Nunca crie encaminhamento de portas no roteador nem libere a porta local para redes públicas.

Para manter o fluxo publicado como está, o perfil `CURA/wokwi.toml` usa o relay local em `localhost:8080`, que encaminha a telemetria sintética à API do Render por HTTPS. O relay lê o token verdadeiro de `CURA/include/secrets.h`; esse token não é incluído no firmware Wokwi. Use o **Private IoT Gateway** para conectar o simulador à porta local `8080`.

Para que o painel aberto em `http://localhost:8080/` mostre dados somente no computador local, selecione `CURA/wokwi.local.toml`, compile com `pio run -e wokwi` e inicie o simulador com o **Private IoT Gateway** ativo. Esse perfil envia as leituras à API local na porta `8000`, que as salva em `CURA/readings.sqlite3`; o dashboard local lê essa mesma API. Ele usa apenas o token de demonstração `dev-token`, nunca o segredo da pulseira. Mantenha a API local em `127.0.0.1`, use esse perfil apenas com dados simulados e não exponha a chave de demonstração à rede. Se alterar a porta da API, ajuste `WOKWI_API_URL` para `http://host.wokwi.internal:<porta>/api/v1/readings`. Redes escolares podem bloquear o Private IoT Gateway ou o acesso às portas locais.

O servidor local do dashboard continua restrito ao próprio computador em `127.0.0.1:8080`. Ao aceitar conexões da rede, a API exige um `DEVICE_TOKEN` e um `ADMIN_SESSION_SECRET` com pelo menos 32 caracteres. Usuário e senha administrativos não têm limite de caracteres por campo; o corpo total do login é limitado a 64 KiB para proteger o servidor. `GET /api/v1/latest` e `GET /api/v1/history` permanecem públicos; logs e ações de alerta exigem uma sessão obtida em `/admin/`. Gravações da pulseira exigem o token do dispositivo. O servidor local encaminha a sessão ao backend sem armazenar a senha. O CORS aceita apenas `http://localhost:8080` e a origem do GitHub Pages.

## Configurar o firmware

Crie `CURA/include/secrets.h` a partir do exemplo e configure SSID, senha, URL HTTPS, CA raiz confiável e token aleatório próprio:

```bash
cd CURA
cp include/secrets.example.h include/secrets.h
```

`secrets.h` é ignorado pelo Git. Configure `DEVICE_API_TOKEN` nesse arquivo para a placa física; use o valor de `DEVICE_TOKEN` do Render. O perfil físico transmite apenas via HTTPS com validação da CA configurada. Os perfis Wokwi usam exclusivamente o token local não secreto `dev-token` para dados sintéticos e não leem o token real do arquivo de segredos.

### Ligações

| Componente | Ligação ao ESP32 DOIT |
| --- | --- |
| MAX30102, MAX30205, MPU6050, MAX17048 SDA | GPIO21 (barramento compartilhado) |
| MAX30102, MAX30205, MPU6050, MAX17048 SCL | GPIO22 (barramento compartilhado) |
| Sensores I2C VCC | 3V3, conforme o breakout |
| Sensores I2C GND | GND comum |
| MAX30102 | Endereço I2C 0x57 |
| MAX30205 | Endereço I2C 0x48 |
| MPU6050 | Endereço I2C 0x68 (AD0 em GND) |
| MAX17048 | Endereço I2C 0x36; medir diretamente a célula 1S |
| Botão, contato 1 | GPIO27 |
| Botão, contato 2 | GND |

O botão usa o pull-up interno do ESP32. Ligue os dispositivos I2C em 3,3 V, com terra comum e apenas um conjunto de resistores pull-up no barramento. O MAX30102 deve ser um breakout compatível com 3,3 V. O firmware evita usar GPIO15 para não interferir na configuração de boot do ESP32.

### Alimentação por bateria

A meta inicial é 12 horas usando uma célula LiPo 1S protegida de 5.000 mAh. Use um módulo de carga com power-path, como um projeto baseado no MCP73871, e um conversor elevador regulado para 5 V, dimensionado para os picos de corrente do Wi-Fi do ESP32. Ligue a saída de 5 V ao pino VIN/5V do DevKit; nunca conecte a célula diretamente ao pino 3V3. Inclua chave e proteção contra curto-circuito, e confirme no módulo de carga que a saída para a carga é apropriada durante a recarga.

O MAX17048 deve medir a célula, não a saída de 5 V do conversor. Os 12 h são uma estimativa de projeto, não uma garantia: meça a corrente média com Wi-Fi, sensores e conversor ativos, incluindo os picos de transmissão, antes de escolher a bateria final. Não use a pulseira como dispositivo médico nem deixe a célula carregando sem supervisão.

## Telemetria e alerta

- O firmware amostra o MAX30102 continuamente e envia telemetria de rotina a cada 10 segundos.
- A temperatura MAX30205 é consultada a cada 10 segundos.
- O MAX17048 informa tensão e carga estimada a cada 10 segundos, sincronizado com a telemetria do dashboard.
- O MPU6050 é amostrado a cada 100 ms; possível queda exige queda livre, impacto e imobilidade sustentada e precisa de calibração no dispositivo final.
- Envios não confirmados são tentados novamente após 15 segundos.
- Ao pressionar o botão, o firmware enfileira um evento de pânico; a fila comporta até quatro eventos em RAM e é perdida se o ESP32 reiniciar.
- O alerta confirmado permanece vigente no painel por 10 minutos. O botão físico é momentâneo; sua liberação não encerra o alerta remoto.
- O dashboard consulta a API a cada 10 segundos.

## Simulação Wokwi

O firmware e o diagrama continuam disponíveis para compilação e simulação. O relay encaminha leituras sintéticas ao endpoint existente `/api/v1/readings`; a API mantém sua autenticação e grava os dados normalmente, e o dashboard os atualiza na próxima consulta.

Compile o firmware e o chip customizado a partir de `CURA/`:

```bash
pio run -e wokwi-render
docker run --rm -v "$PWD":/workspace -w /workspace \
	wokwi/builder-clang-wasm make build-chip
```

Como `wokwi.toml`, `wokwi.local.toml` e `diagram.json` ficam dentro de `CURA/`, ao abrir a raiz do repositório no VS Code selecione **F1 → Wokwi: Select Config File** e escolha o perfil desejado:

- **Painel local neste computador:** selecione `CURA/wokwi.local.toml`, inicie `tools/dev_services.py` e abra o link local exibido no terminal. Habilite o **Private IoT Gateway**, compile com `pio run -e wokwi` e inicie o simulador com **Wokwi: Start Simulator**. As leituras são gravadas na API e no SQLite locais.
- **Site publicado, como já funciona:** selecione `CURA/wokwi.toml`, configure `CURA/include/secrets.h` com o token do Render, inicie `tools/dev_services.py`, habilite o **Private IoT Gateway**, compile com `pio run -e wokwi-render` e inicie o simulador. A telemetria segue para o Render e o dashboard publicado continua atualizando a cada 10 segundos.

Os caminhos de firmware e chips são relativos ao TOML selecionado. Os artefatos de firmware são `CURA/.pio/build/wokwi/firmware.bin` no modo local e `CURA/.pio/build/wokwi-render/firmware.bin` no modo Render; os chips são `CURA/Sensor_Saturacao.chip.wasm`, `CURA/MAX30205.chip.wasm` e `CURA/MAX17048.chip.wasm`. O MAX30102 simulado usa 100 Hz com média de quatro amostras, resultando em 25 amostras por segundo.

Os controles customizados ajustam frequência cardíaca (40-180 bpm), SpO2 (80-100%), temperatura MAX30205 (0-50 °C) e carga simulada da bateria (0-100%). O MPU6050 pode ser ajustado pelos atributos de aceleração do diagrama. Esses controles são apenas simulação; a carga no Wokwi não estima consumo nem comprova autonomia.

Para testar a heurística de queda com Wokwi CLI e `WOKWI_CLI_TOKEN` configurado, execute de `CURA/`:

```bash
wokwi-cli . --scenario fall_detection.scenario.yaml
```

O cenário aplica queda livre (`accelZ=0`), impacto (`accelZ=3`) e repouso (`accelZ=1`) e espera o log serial de possível queda. Sem CLI, repita essa sequência no controle do MPU6050 e aguarde cerca de 9 segundos após o impacto.

Se PlatformIO não estiver disponível no ambiente:

```bash
docker run --rm -v "$PWD":/workspace -w /workspace \
	python:3.12-slim sh -lc \
	'python -m pip install --no-cache-dir platformio && pio run -e wokwi'
```

## Compilar e testar

Com PlatformIO instalado, a partir de `CURA/`:

```bash
pio run -e esp32doit-devkit-v1
pio run -e esp32doit-devkit-v1 -t upload
pio run -e wokwi

# Windows
py -3 -m unittest discover -s test -v

# Linux/macOS
python3 -m unittest discover -s test -v
```

Os testes de API executam cenários simulados reproduzíveis de leitura normal, falta de contato, queda com sinal repetido, pânico, reconhecimento e resolução de alertas. Eles usam um banco temporário e não alteram `CURA/readings.sqlite3`. Para o cenário interativo do MPU6050 no simulador, use `CURA/fall_detection.scenario.yaml`.

A API oferece `POST /api/v1/readings`, `GET /api/v1/latest`, `GET /api/v1/history` e `GET /api/v1/health`. Leituras e histórico são públicos; ações de alerta e `GET /api/v1/admin/logs` exigem `X-Admin-Session`, obtido em `POST /api/v1/admin/login`. `POST /api/v1/readings` exige `X-Device-Token`. A rota de saúde é pública. O proxy local encaminha a sessão administrativa sem armazenar a senha.

No serviço integrado, confira a disponibilidade da API, do banco e dos arquivos do dashboard com:

```powershell
py -3 tools/dev_services.py --check
```

Para executar apenas a API, configure o token correspondente ao firmware e inicie o servidor a partir de `CURA/`:

```bash
export DEVICE_TOKEN=dev-token
python3 api.py
```

## Limites de uso

Este protótipo funciona em simulação e não é um dispositivo médico. Pulso, saturação, temperatura de contato, detecção de quedas e alertas não têm validação clínica. Os avisos do dashboard servem somente para testar o fluxo de software e não devem orientar diagnóstico, tratamento ou resposta a emergências.
