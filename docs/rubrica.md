# Rubrica e formato de saída

## Regras de avaliação
Avaliar a reação hipotética de cada persona ao material disponível, usando notas inteiras de 0 a 10. Cada nota exige justificativa com evidência observável (trecho, região da imagem ou instante do vídeo) e interpretação condicionada ao perfil. Não apresentar a reação simulada como depoimento real.

As âncoras abaixo orientam a escala. Usar valores intermediários quando a evidência justificar. Uma nota 0 significa avaliação mínima; falta de material significa **não avaliável**, representada por `null`, acompanhada do motivo. Nunca converter falta de evidência em zero.

| Dimensão | 0 | 5 | 10 |
| --- | --- | --- | --- |
| Atenção | O material não desperta interesse hipotético na persona. | Um elemento chama atenção, mas o interesse é parcial ou breve. | A mensagem central é percebida e oferece forte motivo de interesse para a persona. |
| Clareza | A persona não consegue entender o que é oferecido nem a ação esperada. | Entende a oferta em parte, com dúvidas relevantes sobre benefício, condições ou próximo passo. | Entende a oferta, o benefício, as condições apresentadas e a ação esperada sem ambiguidades relevantes. |
| Desejo | Não percebe utilidade ou adequação às suas necessidades. | Percebe benefício, mas a prioridade ou adequação é limitada. | Percebe forte adequação e motivação hipotética para considerar a oferta. |
| Confiança | As alegações e os elementos disponíveis geram forte desconfiança. | Há sinais de credibilidade, mas faltam evidências ou condições importantes. | Os elementos apresentados parecem coerentes, transparentes e suficientes para inspirar confiança nessa persona. |

Confiança mede percepção simulada, não veracidade comprovada. Desejo não equivale a intenção real de compra. Nenhuma nota comprova eficácia comercial.

## Objeções
Listar as dúvidas e barreiras hipotéticas por persona. Para cada objeção, registrar a descrição, o elemento que a motivou e o que precisaria ser esclarecido ou verificado. Se não houver objeção identificável, usar lista vazia e explicitar as limitações; não afirmar ausência de barreiras reais. Fatos não verificados ficam marcados **a conferir**.

## Formato do relatório futuro
Salvar em `saidas/<identificador-da-avaliacao>.md`. Usar o modelo abaixo como estrutura, sem tratá-lo como resultado já produzido.

```markdown
# Avaliação simulada: <identificador>

- Data: <data>
- Entrada: <página ou criativo; formato; caminho local; URL de referência opcional>
- Oferta e público-alvo: <descrição fornecida ou não informado>
- Método: <manual ou identificação do modelo local gratuito, se implementado>
- Cobertura: <partes efetivamente avaliadas e partes indisponíveis>
- Limitações: <dados ausentes, hipóteses e restrições>
- Painel: <total; contagem por grupo: 60% alvo / 20% vizinhos / 10% fora / 10% céticos>

## Persona: <id e nome fictício>
- Grupo: <público-alvo | vizinhos | fora do público | céticos>
- Perfil hipotético: <necessidades, contexto e critérios de decisão>

| Dimensão | Nota (0–10 ou null) | Evidência observável | Justificativa ou motivo de não avaliação |
| --- | --- | --- | --- |
| Atenção | <nota> | <referência> | <texto> |
| Clareza | <nota> | <referência> | <texto> |
| Desejo | <nota> | <referência> | <texto> |
| Confiança | <nota> | <referência> | <texto> |

### Lista de objeções
- Objeção: <barreira hipotética>
  - Origem no material: <referência ou ausência observada>
  - A esclarecer/verificar: <questão pendente>

Repetir a seção de persona para todos os integrantes do painel.

## Síntese qualitativa
- Objeções recorrentes: <lista com ids das personas>
- Divergências entre grupos: <descrição>
- Hipóteses para validação real: <lista, sem promessa de resultado>

Aviso: é simulação, não prova de venda. Teste real com R$ pequeno continua sendo a verdade. As notas não são probabilidades de compra.
```

Preservar as notas individuais; uma síntese não deve ocultar diferenças entre grupos. Não é necessário calcular nota global. Esta entrega não contém avaliações, personas preenchidas nem conteúdo comercial.
