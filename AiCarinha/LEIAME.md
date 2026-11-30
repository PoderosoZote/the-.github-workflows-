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
- `apps`: `"nome falado": "caminho do exe"`.
- `model_size`: `small` (padrão). `base` = mais leve; `medium` = mais preciso.

Log: `%APPDATA%\AiCarinha\log.txt`.

## Testar primeiro
- Campo do chat do Claude: localizado via UI Automation. Se não achar, digita no foco atual — conferir no log.
- Prompt no Gemini: depende do campo vir focado ao carregar (`gemini_load_wait_s`).
