# motionproof - progresso (29/12/2026)

## Pronto
- R8 (29/12): saída suave por preto em filme escuro não conta mais como quadro estranho; a regra olha se o contraste já vinha caindo, então quadro preto em cena escura e discreta reprova. Três testes novos em `tests/test_preflight.py`.
- Skill completa: SKILL.md (9 passos), references/, data/ (zonas seguras, loudness, tokens, vocabulario), templates/.
- Scripts: doctor, render, probe, review (R1 a R6), master, beats, ledger, e (07/12/2026) emphasis, seekcheck, duck, blind.
- Regras de layout W3 a W7 no probe: avisos por padrao, `--strict-style` reprova, `--skip` e `data-allow-*` desligam.
- master.py: loudness em dois passes, limitador se o pico passar do alvo, duracao igual a do video, fade.
- beats.py: `grid`, `check`, `detect --audio` (librosa opcional, venv isolado) e `check --audio` (cortes contra as batidas reais e contra o acaso; so julga com 8 ou mais cortes).
- Lote motionmaxxing (Apache-2.0, so as ideias, codigo proprio), cada ferramenta testada em filme real:
  - `emphasis.py` (E1, orcamento de enfase): quantas coisas se movem ao mesmo tempo, por segundo; avisa com mais de 3 em mais de 20% dos segundos. Calibrado em 14 filmes reais: 3 avisam, entre eles o reel Brilho Empresas (parede de 540 placas, aprovado, ocupado de proposito). Por isso e leitura e nao entra no RESULT do review.py.
  - `seekcheck.mjs` (S1, pureza do seek): mesmo instante em ordem direta, inversa e embaralhada, PSNR minimo 80 dB. Tres paginas HyperFrames reais e o template passam; o filme da Helen Cristina reprova (23 a 29 dB, brilho branco no canto so na primeira visita, conferido a olho).
  - `duck.py` (D1 a D3): musica baixa 12 dB fixos sob a voz (curva de ganho com antecipacao, nao compressor) e a medicao de profundidade, margem voz sobre musica e bombeamento. Em fala real sobre a trilha mx_124: sem ducking 0 dB e margem -5,8 dB; com 12 dB a margem fica 6,4 dB (reprova D2) e so passa com `--music-gain -8` (14,4 dB).
  - `blind.py`: revisao cega A/B (nomes e tags tirados, lado aleatorio, pagina lado a lado, chave fora da pasta, `reveal` imprime o comando do ledger). Testado com dois reels reais.
  - `render.mjs --shutter N --shutter-angle`: motion blur por subquadros (tmix). Quadrado a 20 px por quadro: 0 pixels de borda cinza sem blur, 2400 com 4 subquadros a 360 graus; 7,7 fps contra 22 fps.
- Bateria offline: `python tests/run_all.py` 103 passados, 0 falhas, 29/12/2026.
- Tarefa B (cortes contra batidas, reel real "Teste antes de pagar", Sistemas, 23,5 s, trilha mx_124): o `review.py` nao acha corte duro (as juntas sao varreduras), e os "17 de 17" da sessao do reel eram circulares (os cortes saem da mesma grade do detect). Medida independente: 13 eventos lidos dos pixels do MP4 (maximos locais da energia de movimento) contra as batidas do librosa na trilha: 8 de 13 a no maximo 1 quadro (62%) contra 14% de acaso; 12 de 13 a no maximo 2 quadros contra 28%; os tres cortes duros (4,40 s, 6,33 s, 8,27 s) caem em 0, 0 e -1 quadro. No audio misturado do MP4 (com efeitos): 7 de 13. Acima do acaso, entao nenhum ajuste nem rerender; o arquivo entregue nao foi mexido.
- Repositorio publico: https://github.com/producoestiagopaulino-source/motionproof (ramo main).

## Feito em 08/12/2026 (filmes com fala e clipe por baixo)
- `speech.py` (S0-S9), `picture.py` (P0-P5), `frames.py`, `plan.py`, `proof.py`, `speechlib.py`, `data/speech.json`, `profiles/fala-vertical.json`, `references/speech.md`; `review.py` ganhou R7 (paridade audio/video) e `--flat-gap-max`.
- Calibrado num filme real com fala: a mix aceita passa; 4 defeitos de audio injetados (estalo de 60 ms, musica subindo na pausa, impacto sobre palavra, corte seco) e 7 de imagem (faixa, banda de luz, escurecer, desfoque, zoom de impacto, caixa solta, trecho repetido) reprovam. Testes em `tests/test_speech.py` (24) e `tests/run_all.py`.
- A voz da mix tem EQ e ganho proprios: subtrair so um ganho dava falso positivo debaixo das palavras; a funcao de transferencia mais ganho por 0,5 s resolveu. `min(residuo, mix)` evita contar o que a mix removeu (estalo de boca).

## Feito em 08/12/2026, parte 2 (master e contrato)
- `master.py` detecta o fallback do loudnorm (pergunta o `normalization_type` do segundo passe): quando seria dinamico, usa UM ganho fixo (LUFS alvo menos LUFS medido) mais limitador, e confere a propria saida com `gain.py`; sai com 1 se uma janela calma subir mais de 1 dB. Antes, num filme de fala com pausa longa, o loudnorm dinamico subia a pausa 4,4 dB (spread de 6,3 dB entre janelas de 1 s) e LUFS e pico continuavam no alvo; agora o spread cai para 0,9 dB (so o limitador nas partes altas).
- `master.py --dynamic-ok` mantem o comportamento antigo (loudnorm dinamico) para material sem voz nem cama; com ganho fixo o limitador entra desde a primeira tentativa, e so a SUBIDA de janela calma acima de 1 dB e fatal (descida por limitador e so aviso). No filme de teste denso (cliques a +10 dBFS depois do ganho) o fixo fica em -22 LUFS e o dinamico em -15,9: e a mix que precisa baixar os golpes.
- `gain.py` (G1, ganho uniforme do master): ganho por janela de 1 s, entrada contra saida, fora do fade final e do silencio; subida acima de 0,5 dB avisa e acima de 1 dB reprova, descida (limitador) avisa acima de 1 dB e reprova acima de 3 dB; `--expect-db` fixa a referencia. `proof.py` roda G1 quando o manifest tem `master_input`.
- `contrato.py` + `data/contract.json` + `references/contrato.md`: contrato de requisitos por trecho (`forbid` familias, `allow`, `require` regras), `--init`, `--lint`, `--list-rules`; audita as camadas que os cues declaram em cada trecho, tabela regra x resultado com evidencia (speech.py, picture.py, review.py, gain.py rodados por trecho), sai com 1 se houver violacao, e gera `REVISAO.md` e o pacote de quadros e recortes para a unica revisao visual. Regra que nao deu para medir e NOT MEASURED, nunca PASS; `--strict` reprova isso e WARN. SKILL.md ganhou o passo 1b (escrever o contrato antes de codar).
- Testes: `tests/test_master.py` (8) e `tests/test_contrato.py` (15), ligados no `run_all.py`.

## Feito em 08/12/2026, parte 3 (preflight: menos erro, menos render)
- Origem: o filme novo de medicao (reel com voz, 38 s) levou 3 renders completos, ~11 remixes, 5 rodadas de layout; com todos os gates em PASS a revisao independente deu 6/10 (quadro preto na entrada do clipe do logo, giro do logo, tarja varrida, virada de pagina, estrelas, acento batendo na linha de cima). O filme nao foi entregue.
- `asset_probe.py`: le todos os quadros de um ativo reaproveitado (quadros vazios no inicio e no fim, quadro em que a animacao propria assenta, alfa com decodificador libvpx para VP9, audio, cor dos cantos), tira com primeiro, ultimo, o de assentar e 6 do meio (alfa sobre magenta) e imprime a receita aprovada de um arquivo de receitas (`--recipes` ou `MOTIONPROOF_RECIPES`).
- `code_lint.py`: le o codigo (tsx/jsx/ts/js/html/css) antes do render: familias wipe (scaleX/clip-path/mascara animados), transition, pageflip (rotateX/Y), sparkle (Star/Sparkle), shake; layout: line-height < 1.12 (FAIL com maiuscula acentuada), overflow perto de fonte >= 120 px, video sem trim, Math.random. FAIL so na familia que o contrato proibe; `lint-ok: motivo` na linha libera.
- `review.py`: R8 (1-3 quadros que nao pertencem a nenhum vizinho; `--blip-max`) e R9 (quadro 0 vazio; FAIL com `--first-frame-required`).
- `contrato.py`: campos `source`, `assets`, `recipes`; `--lint` roda o preflight (code_lint + asset_probe) e sai com 1 em padrao proibido; o audit completo inclui as linhas de codigo e ativos; familias novas `pageflip` e `sparkle`; regras `no_blips`, `first_frame_full`, `asset_recipe`, `layout_clean`, `entries_exits`; template ja com esses defaults; `REVISAO.md` traz o checklist fixo de layout.
- `stills.mjs` (Remotion): um bundle e um navegador, quadro 0, ultimo, cada cue -1/0/+2/+6, bordas dos trechos, folha de contato; medido num reel real: 4 stills em 15 s (bundle 9 s) contra 2-3 min de render completo. Apaga o bundle no fim.
- `pipeline.py`: cadeia em um comando com cache por etapa (comando + conteudo das entradas + saidas presentes), pausa para olhar depois dos stills (`stop`), tempo por etapa no fim e em `pipeline-times.jsonl`.
- `mixvoice.py`: a mix de referencia de filme com voz (voz intocada, cama filtrada e nivelada 22 LU abaixo, efeitos 0,2 s a -32 dB do pico da voz, fade linear com cauda audivel, duracao exata, mux do pre-master).
- Docs: SKILL.md (passos 1b, 1c, 5 e o comando unico), references/contrato.md (preflight, receita, stills, checklist de layout, pipeline), review.md (R8, R9), speech.md (mixvoice), README.
- Testes: `tests/test_preflight.py` (29), ligado no `run_all.py`.

## Feito em 29/12/2026 (correcao do metodo de video)
- Direção assina só "Project X" (Tiago, 29/12): `label_fail` em `data/brands.json`, reprovado pelo `code_lint.py`; teste em `test_preflight.py` (79 passam).
- `review.py --contrato`: `end_card {start,end}` isenta so a tela parada do R2 no intervalo; quadro vazio e R3 continuam valendo. Cauda muda de exatamente 0,30 s passava do limite por arredondamento: corrigido. Medido em 3 filmes prontos (ReelDirecao6, project-x-sistemas-D, ReelBrilho9): sem `--contrato` a saida e identica a anterior; com o cartao declarado, o R2 do ReelDirecao6 passa.
- `mixvoice.py`: fade padrao medido na cama pelo limiar do R6 (cerca de 0,4 s a 22 LU), no lugar de 1,3 s fixo; avisa quando a cama e baixa demais (26 LU ou mais). ffmpeg nunca le o teclado (tambem em `review.py` e nas etapas do `pipeline.py`).
- `ledger.py`: so aceita rotulo de `data/vocabulary.json` (detalhe em `--note`); eixo `message`; linha antiga em texto livre aparece como BY HAND e a resposta vira NOT PROVEN, nunca "nothing repeats"; marca com ou sem `projectx-` e a mesma, e marca sem filme responde NO HISTORY; lista filmes sem veredito.
- `pipeline.py`: `--init remotion|html` imprime a cadeia com previa de 6 s com som, aprovacao, rascunho em meia resolucao e `review.py`; o passo `render` e recusado sem os dois portoes antes, tambem com `--only render`. Passo sem `outputs` so confere e nao refaz os seguintes.
- `speech.py` S5: efeito declarado que toca palavra reprova, forte ou suave, em qualquer volume (tolerancia de 0,05 s so para o erro dos tempos; sem `dur` na cue, assume 0,5 s ou mais).
- Textos: efeito nunca sobre palavra, musica constante com fala do Tiago, zona do portao e zona de conforto, o que RESULT PASS cobre.

## Em aberto
- Sobreposicao de texto em Remotion: `renderStill` nao da acesso ao DOM, e texto em canvas ou 3D nao tem caixa. Fica com o checklist e o revisor (HTML ja tem W1 no `probe.mjs`).
- Terco da base vazio: o lint do projectx-videos acusou 68 amostras num filme postado; sem limiar confiavel, nao virou gate.
- Medicao no filme novo concluida (08/12); o filme foi parado e apagado sem entrega. Ajustes que ele revelou: parte 3 acima.
- code_lint e por arquivo, nao por trecho de tempo: padrao usado so fora da fala (abertura) reprova se a familia for proibida em algum trecho; marcar `lint-ok: motivo`.
- R8 olha a media de luminancia: um quadro estranho com o mesmo brilho dos vizinhos (cor diferente, mesma luz) passa; quadro vazio curto e pego.
- stills.mjs so Remotion (HTML usa `render.mjs --still`); o bundle copia a pasta public (no Windows nao ha symlink): projeto com public de GB leva mais tempo no bundle.
- Varredura/tarja/virada nao tem gate de pixel; so o lint do codigo e o checklist.
- Contrato: familias e palavras do `data/contract.json` crescem com o uso; sem OCR (contatos e icones inteiros ficam para os olhos); trecho `graphic` so e auditado pelos cues.
- G1 compara janelas de 1 s por RMS: um limitador muito forte em parte alta aparece como descida e so reprova acima de 3 dB.

- Sugestoes nao feitas: texto ou icone cortado na borda sem clipe de referencia; peca que aparece so em parte quando nao ha clipe (precisa de plano de fundo de referencia); casar o SFX com o evento visual medido nos quadros (hoje por cues); gate de borda so mede lados, nao cantos; Whisper do render vs roteiro demora (modelo small, CPU).
- picture.py compara por mapeamento escala+deslocamento: clipe em picture-in-picture ou girado nao e casado.
- Orcamento de enfase no nivel do roteiro (no maximo 25% dos beats sao "o ponto", CTA no maximo 25% do filme, veto a objeto fixo em 3 ou mais planos) ficou de fora: precisa de storyboard estruturado, hoje so esta escrito em references/direction.md.
- `beats.py check --report` usa os cortes do `review.py`, que so ve corte duro; filme feito de varreduras precisa de `--cuts` vindo do projeto.
- Grao no render (parte da ideia 4 do motionmaxxing) nao feito: so o blur.
- E1: limites (3 coisas, 20% dos segundos) calibrados em 14 filmes; revisar quando houver mais filmes com veredito do Tiago.
- seekcheck nao cobre Remotion (puro por construcao; provar renderizando o mesmo quadro duas vezes).
- Captura de marca por site, voz, efeitos e musica, regra de flash vermelho.
- Valores de zona segura de TikTok e Shorts sao aproximados.
- Checagem de DOM para Remotion (hoje so pelos pixels do MP4 e helpers no codigo).
- Limites das regras W: W4 avisa demais em titulo de 2 linhas alinhado a esquerda no vertical; W5 nao ve revelacao por opacidade ou mascara; W6 nao ve barra em SVG ou canvas; W7 usa faixa fixa de cinza.
- Sem teste proprio para `data-diegetic` nas regras W e para cada escape individual.
- `beats.py detect` nao distingue tempo forte: ouvir uma vez antes de usar como `--offset`.

## Pendente do Tiago
- Nada. Decisoes de 13/11: loudness -14 LUFS com pico -2 dBTP (data/targets.json), perfil `profiles/default-vertical.json`, nome motionproof mantido.
- O filme da Helen Cristina (`Projects\helen-cristina-hyperframes`) reprova no seekcheck: o render direto nao e afetado, mas um render de trecho (`--from`) ou rolar a linha do tempo mostra o brilho do canto. Corrigir so se for refazer trecho.

## Armadilhas
- Commits usam o e-mail noreply do GitHub, nao o pessoal.
- Fixtures de video sao geradas pelo ffmpeg em pasta temporaria; nada binario no repositorio.
- librosa roda em venv isolado (uv, Python 3.12), nunca no Python do sistema; apagar o venv ao fechar.
- `seekcheck` compara por PSNR (80 dB), nao por byte: o primeiro quadro frio de um filme real difere do quadro quente em 1 nivel de poucos pixels.
- `duck.py check` compara com a musica original: o nivel de cama (`--music-gain`) nao conta como ducking, passe o mesmo valor nos dois comandos.
- asset_probe de VP9 com alfa precisa do decodificador libvpx-vp9 (o nativo ignora o canal alfa).
- Heredoc do bash come barra invertida: ao editar Python com regex ou `\s` use Edit ou arquivo, nao `python - <<EOF`.
