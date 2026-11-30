
import torch
import torch.nn as nn
import torch.nn.functional as F


class TransformerBlock(nn.Module):
    def __init__(self, config):
        super().__init__()

        self.norm1 = nn.LayerNorm(config["n_embd"])
        self.norm2 = nn.LayerNorm(config["n_embd"])

        self.attention = nn.MultiheadAttention(
            embed_dim=config["n_embd"],
            num_heads=config["n_heads"],
            dropout=config["dropout"],
            batch_first=True
        )

        self.mlp = nn.Sequential(
            nn.Linear(config["n_embd"], 4 * config["n_embd"]),
            nn.GELU(),
            nn.Linear(4 * config["n_embd"], config["n_embd"]),
            nn.Dropout(config["dropout"])
        )

        self.dropout = nn.Dropout(config["dropout"])

    def forward(self, x):
        z = self.norm1(x)
        length = z.size(1)

        causal_mask = torch.triu(
            torch.ones(
                length, length,
                device=x.device,
                dtype=torch.bool
            ),
            diagonal=1
        )

        attention, _ = self.attention(
            z, z, z,
            attn_mask=causal_mask,
            need_weights=False
        )

        x = x + self.dropout(attention)
        x = x + self.mlp(self.norm2(x))

        return x


class TanzaniaFoundationAI(nn.Module):
    def __init__(self, config):
        super().__init__()

        self.config = config

        self.token_embedding = nn.Embedding(
            config["vocab_size"],
            config["n_embd"]
        )

        self.position_embedding = nn.Embedding(
            config["block_size"],
            config["n_embd"]
        )

        self.dropout = nn.Dropout(config["dropout"])

        self.blocks = nn.ModuleList([
            TransformerBlock(config)
            for _ in range(config["n_layers"])
        ])

        self.final_norm = nn.LayerNorm(config["n_embd"])

        self.lm_head = nn.Linear(
            config["n_embd"],
            config["vocab_size"],
            bias=False
        )

        self.lm_head.weight = self.token_embedding.weight

        self.apply(self._init_weights)

        # Initialize tied embeddings only once.
        nn.init.normal_(
            self.token_embedding.weight,
            mean=0.0,
            std=0.02
        )

    def _init_weights(self, module):
        if isinstance(module, nn.Linear):
            if module.weight is not self.token_embedding.weight:
                nn.init.normal_(module.weight, mean=0.0, std=0.02)
            if module.bias is not None:
                nn.init.zeros_(module.bias)

        elif isinstance(module, nn.Embedding):
            nn.init.normal_(module.weight, mean=0.0, std=0.02)

    def forward(self, input_ids, targets=None):
        batch_size, seq_length = input_ids.shape

        if seq_length > self.config["block_size"]:
            raise ValueError("Input sequence exceeds block_size")

        positions = torch.arange(
            seq_length,
            device=input_ids.device
        )

        x = (
            self.token_embedding(input_ids)
            + self.position_embedding(positions)
        )

        x = self.dropout(x)

        for block in self.blocks:
            x = block(x)

        x = self.final_norm(x)
        logits = self.lm_head(x)

        loss = None

        if targets is not None:
            loss = F.cross_entropy(
                logits.reshape(-1, logits.size(-1)),
                targets.reshape(-1),
                ignore_index=0
            )

        return logits, loss

    @torch.no_grad()
    def generate(
        self,
        input_ids,
        max_new_tokens=100,
        temperature=0.8,
        top_k=50,
        eos_token_id=3
    ):
        self.eval()

        for _ in range(max_new_tokens):
            context = input_ids[:, -self.config["block_size"]:]

            logits, _ = self(context)

            logits = logits[:, -1, :] / max(temperature, 1e-5)

            if top_k is not None:
                k = min(top_k, logits.size(-1))
                values, _ = torch.topk(logits, k)
                logits[logits < values[:, [-1]]] = float("-inf")

            probabilities = F.softmax(logits, dim=-1)

            next_token = torch.multinomial(probabilities, num_samples=1)

            input_ids = torch.cat(
                (input_ids, next_token),
                dim=1
            )

            if next_token.item() == eos_token_id:
                break

        return input_ids
