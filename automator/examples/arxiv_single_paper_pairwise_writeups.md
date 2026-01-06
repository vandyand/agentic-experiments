# Arxiv single-paper pairwise writeups

## Paper PDF URL
{ $ref: "$.nodes.choose_paper.output.message" }

## Writeups A and B
{ $ref: "$.nodes.generate_pair_writeups.output.text" }

## Judge decision
{ $ref: "$.nodes.judge_pairwise.output.text" }
