"""Offline multilingual sentence matching. Scores measure similarity, not accuracy."""

from functools import lru_cache

from tender_ai.ai.setup_ai import FOLDER

# Compare each passage with both the desired meaning and common distractions.
EXAMPLES = {
    "deadline": [
        "The last day to deliver a bid is DATE",
        "Proposals must arrive at the contracting authority by DATE",
        "Submissions close on DATE",
        "Le offerte dovranno essere presentate entro DATE",
        "Scadenza per la consegna delle proposte DATE",
        "Scadenza per la ricezione delle offerte DATE",
        "Termine ultimo per la ricezione delle domande di partecipazione DATE",
    ],
    "contract_value": [
        "The total budget for this procurement is AMOUNT",
        "The estimated worth of the entire contract is AMOUNT",
        "Il valore totale dell'appalto è pari ad AMOUNT",
        "La spesa prevista per l'intero servizio ammonta a AMOUNT",
    ],
    "eligibility": [
        "Only companies with previous experience on similar contracts may participate",
        "Applicants need a valid professional licence to qualify",
        "Bidders must demonstrate sufficient annual revenue",
        "Sono ammessi solo operatori con esperienza in servizi analoghi",
        "Per partecipare è necessario possedere la certificazione professionale",
        "Requisiti minimi di capacità economica e finanziaria dei concorrenti",
    ],
    "penalties": [
        "A daily fine is charged for late delivery",
        "The supplier will pay damages for each day of delay",
        "Per ogni giorno di ritardo si applica una sanzione pecuniaria",
        "In caso di inadempimento sarà applicata una penale",
    ],
    "other": [
        "Deadline to ask questions or request clarification DATE",
        "Opening of tenders on DATE",
        "Published on DATE",
        "Contract starts DATE",
        "Termine per i chiarimenti DATE",
        "Seduta di apertura delle offerte DATE",
        "Data di pubblicazione DATE",
        "Data di scadenza del contratto DATE",
        "The bid security deposit is AMOUNT",
        "Importo della garanzia AMOUNT",
        "The cost of labour and safety is AMOUNT",
        "Costi della sicurezza AMOUNT",
        "Payment due by DATE",
        "Payment terms and conditions",
        "Il contratto ha durata di dodici mesi",
        "Criminal convictions",
        "Instructions for uploading files",
        "Modalità di presentazione delle offerte",
    ],
}


class Encoder:
    """Turn sentences into lists of numbers, so that sentences with a similar meaning get similar numbers.

    The model runs on this computer. Nothing is sent anywhere.
    """

    def __init__(self):
        """Load the model. Its packages are optional, so they are only imported here."""
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        ort.disable_telemetry_events()
        self.np = np
        self.tokenizer = Tokenizer.from_file(str(FOLDER / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=128)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 3
        self.session = ort.InferenceSession(
            str(FOLDER / "model_quint8_avx2.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self.labels = [key for key, texts in EXAMPLES.items() for _ in texts]
        self.examples = self.encode([text for texts in EXAMPLES.values() for text in texts])

    def encode(self, texts):
        """Return one row of numbers for each text. Multiply two rows to see how alike the texts are."""
        np = self.np
        tokens = self.tokenizer.encode_batch(texts)
        ids = np.asarray([t.ids for t in tokens], dtype=np.int64)
        mask = np.asarray([t.attention_mask for t in tokens], dtype=np.int64)
        inputs = dict(input_ids=ids, attention_mask=mask, token_type_ids=np.zeros_like(ids))
        hidden = self.session.run(None, {i.name: inputs[i.name] for i in self.session.get_inputs()})[0]
        # Mean pooling excludes padding. Normalize so dot products are cosine similarities.
        pooled = (hidden * mask[:, :, None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)
        return pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)

    def classify(self, texts):
        """Decide whether a clause is mandatory, conditional, excluded or unclear."""
        for offset in range(0, len(texts), 24):
            matrix = self.encode(texts[offset : offset + 24]) @ self.examples.T
            for row in matrix:
                scores = {k: -1.0 for k in EXAMPLES}
                for label, score in zip(self.labels, row):
                    scores[label] = max(scores[label], float(score))
                best, second = sorted(scores, key=scores.get, reverse=True)[:2]
                yield best, round(scores[best], 4), round(scores[best] - scores[second], 4)


@lru_cache(maxsize=1)
def encoder():
    """Load the local sentence model for reuse across passages."""
    return Encoder()
