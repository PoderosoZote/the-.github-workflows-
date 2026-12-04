# Ai Carinha — comandos por voz (Windows)

## Gerar o .exe
1. Python 3.10+ instalado (marcar "Add to PATH").
2. Rodar `build.bat`. O AiCarinha.exe sai na própria pasta (arquivos temporários ficam fora do OneDrive).
3. Primeira execução baixa o modelo de voz (precisa de internet uma vez). Depois funciona offline.

## Uso
Diga **"Ai Carinha"** + comando, na mesma frase ou logo depois do bipe.

| Fala | Ação |
|---|---|
| Ai Carinha, crie um site para a doceria | Digita e envia no Claude Desktop |
| Ai Carinha, Claude novo projeto <prompt> | Nova conversa no Claude + prompt |
| Ai Carinha, abrir o Claude | Só abre/foca o Claude |
| Ai Carinha, enviar / pode começar | Aperta Enter no Claude |
| Ai Carinha, abrir o Gemini [e perguntar <texto>] | Abre o Gemini no Chrome |
| Ai Carinha, pesquisar <termo> | Pesquisa no Google pelo Chrome |
| Ai Carinha, abrir calculadora | Abre app cadastrado em `apps` |
| Ai Carinha, pausar escuta | Pausa (retomar pelo atalho ou bandeja) |

Qualquer fala sem palavra-chave vai direto para o Claude.

### Palavra de ativação
Aceita as variações que o reconhecimento costuma escrever: "Aí, carinha", "Ei Karinha",
"Hey carinha", "A carinha", "Aicarinha" e também "Ok, Ai Carinha..." (até a 4ª palavra).
Também "Ai Karina" / "Carina". Palavras parecidas no meio da conversa ("farinha", "marinha",
"ela caminha", "que carinha fofa") **não** ativam: "Carinha" sozinho só vale no começo da frase.
Para trocar ou adicionar outra: `"wake_words": ["ai carinha", "ei computador"]` no config.json.
Se estiver aceitando coisa demais, suba `wake_fuzzy` (ex.: 0.85); se não estiver ouvindo, baixe (ex.: 0.7).

### Apps
Não precisa mais cadastrar tudo: o Ai Carinha encontra sozinho os apps do Menu Iniciar e da
Microsoft Store (WhatsApp, Spotify, Word, Discord, VS Code...). Tolera erro de pronúncia:
"abrir o uórd", "abre o spotfai", "abrir whats", "abrir code".
Bandeja > **Ver apps reconhecidos** mostra a lista. Para apelidos, use `"apps"` no config.json
(ex.: `"musica": "spotify:"`) e depois bandeja > **Recarregar configuração e apps**.
Verbos aceitos: abrir/abre/abra, iniciar, executar, rodar, ligar. Dizer só o nome ("Ai Carinha, Spotify") também abre.

## Segurança
- Sem área de transferência: texto digitado via SendInput Unicode.
- Só digita se a janela em foco for `claude.exe` ou `chrome.exe` (allowlist).
- Atalho de emergência: **Ctrl+Alt+P** pausa/retoma (fecha o microfone).
- Roda sem administrador.

## Indicador no canto da tela
Logo no canto inferior direito, por cima de tudo, sem pegar foco nem bloquear cliques.
- Apagado: esperando a palavra de ativação
- Verde, pulsando com a voz: ouvindo
- Amarelo girando: entendendo o que foi dito
- Azul pulsando: "Pode falar" (ouviu só "Ai Carinha")
- Azul girando: executando o comando
- Verde fixo: feito · Vermelho, tremendo: não deu certo
- Cinza: pausado

Trocar o logo sem recompilar: salvar o PNG como `%APPDATA%\AiCarinha\logo.png` e reabrir o app.

## Configuração
`%APPDATA%\AiCarinha\config.json` (criado na 1ª execução). Ajustar:
- `claude_path`, `chrome_path` se instalados em outro lugar.
- `claude_new_chat_hotkey` (padrão `ctrl+n`) — confirmar no seu Claude Desktop.
- `apps`: apelidos `"nome falado": "caminho, .lnk, protocolo (spotify:) ou shell:AppsFolder\\..."`.
- `input_device`: `null` = microfone padrão; ou o número / parte do nome (ex.: `"Headset"`). A lista de microfones sai no log ao iniciar.
- `min_rms`: volume mínimo de fala. Ruído de ventilador/TV dispara o indicador? suba (0.02). Não ouve você? desça (0.006).
- `vad_aggressiveness`: 3 (padrão) ignora mais ruído.
- `model_size`: `small` (padrão). `base` = mais leve; `medium` = mais preciso.

Log: `%APPDATA%\AiCarinha\log.txt`.

## Se ficar em loop "Ouvindo / Entendendo / Executando"
Corrigido na versão 4 do config (atualiza sozinho ao abrir o .exe novo). Causas eram:
o prompt do reconhecimento listava comandos e o Whisper "ouvia" esses comandos no ruído;
o bipe do próprio app era captado como fala; e falas acumuladas na fila eram executadas em sequência.
Agora: ruído e frases inventadas ("Obrigado.", "Legendas pela comunidade...") são descartados
(aparece "Ignorado" no log), o microfone fica surdo durante bipes/execução e a fila é limpa após cada comando.

## Testar primeiro
- Campo do chat do Claude: localizado via UI Automation. Se não achar, digita no foco atual — conferir no log.
- Prompt no Gemini: depende do campo vir focado ao carregar (`gemini_load_wait_s`).
