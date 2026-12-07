# motionproof - progresso (07/12/2026)

## Pronto
- Skill completa: SKILL.md (9 passos), references/, data/ (zonas seguras, loudness, tokens, vocabulario), templates/.
- Scripts: doctor, render (HTML para MP4 via Chrome/Edge), probe (DOM: tamanho, contraste, zona segura, corte, tempo de leitura), review (MP4: R1 a R6), master (loudness em dois passes, limitador se o pico passar do alvo, duracao igual a do video, fade), beats, ledger (anti-repeticao).
- Adaptadores Remotion (TypeScript) e HyperFrames.
- Regras de layout W3 a W7 no probe (kicker sobre headline, layout de slide, headline digitada, barra de progresso, cartao de interface generico): avisos por padrao, `--strict-style` reprova, `--skip` e `data-allow-*` desligam.
- master.py: trilha densa nao fica mais acima do pico alvo (alimiter + nova medicao, ate 4 tentativas; sai com codigo 1 se nao chegar) e a saida tem a duracao do video de entrada. Validado no ReelSistemas8: -14,1 LUFS, pico -2,7 dBTP, 25,301 s (commit f50a383).
- beats.py (07/12/2026): modo `detect --audio <trilha>` acha o BPM e as batidas reais com librosa (opcional, Python 3.12+; sem librosa sai com codigo 2 e a linha de instalacao). `check --audio` compara os cortes com as batidas reais e com o acaso (2 x tolerancia / duracao da batida); com menos de 8 cortes nao julga. Testado na trilha mx_113 do projectx-videos: 123 bpm, 251 batidas, 0,6 s de processamento; 5 cortes na batida = 100% contra 14% de acaso.
- Bateria offline: `python tests/run_all.py`; com `--skip-browser` 32 passados, 0 falhas (07/12/2026).
- Repositorio publico: https://github.com/producoestiagopaulino-source/motionproof (ramo main).

## Em aberto
- Ideias avaliadas em 07/12/2026 no motionmaxxing (Apache-2.0: aproveitar a ideia, escrever codigo proprio, sem copiar): 1) orcamento de enfase como regra medida (no maximo 25% dos beats sao "o ponto", CTA no maximo 25% do filme, veto a objeto fixo em 3 ou mais planos; hoje so esta escrito em references/direction.md); 2) teste de pureza do seek (cada quadro deve ser funcao pura do tempo); 3) revisao cega A/B (lado aleatorio, nota, veredito que volta ao ledger); 4) motion blur por subquadros e grao no render; 5) mixagem com ducking previsivel da voz sobre a trilha.
- Captura de marca por site, voz, efeitos e musica, regra de flash vermelho.
- Valores de zona segura de TikTok e Shorts sao aproximados.
- Checagem de DOM para Remotion (hoje so pelos pixels do MP4 e helpers no codigo).
- Limites das regras W: W4 avisa demais em titulo de 2 linhas alinhado a esquerda no vertical; W5 nao ve revelacao por opacidade ou mascara; W6 nao ve barra em SVG ou canvas; W7 usa faixa fixa de cinza.
- Sem teste proprio para `data-diegetic` nas regras W e para cada escape individual.
- `beats.py detect` nao distingue tempo forte: a primeira batida detectada pode nao ser o primeiro tempo do compasso; ouvir uma vez antes de usar como `--offset`.

## Pendente do Tiago
- Nada. Decisoes tomadas em 13/11: loudness -14 LUFS com pico -2 dBTP (data/targets.json) e perfil `profiles/default-vertical.json`; nome motionproof mantido (repositorios homonimos sao de outros donos).

## Armadilhas
- Commits usam o e-mail noreply do GitHub, nao o pessoal.
- Fixtures de video sao geradas pelo ffmpeg em pasta temporaria; nada binario no repositorio.
- librosa roda em venv isolado (nao esta no Python do sistema): instalar so quando precisar de `detect`.
