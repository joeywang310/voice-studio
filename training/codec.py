"""Construct teacher-forced targets in the same order used in Qwen3-TTS ICL."""


def teacher_forcing(model, prefix, pad, samples):
    import mlx.core as mx

    codes = model.speech_tokenizer.encode(mx.array(samples)[None, None, :]).astype(
        mx.int32
    )
    codec = model.talker.get_input_embeddings()(codes[:, 0, :])
    for i, embedding in enumerate(model.talker.code_predictor.codec_embedding):
        codec = codec + embedding(codes[:, i + 1, :])
    # The final reference state predicts target[0]. Frame t then predicts t+1.
    # Exclude EOS so the training set doesn't teach its own phrase lengths.
    inp = mx.concatenate([prefix, (codec + pad)[:, :-1, :]], axis=1)
    return inp, codes[:, 0, :]
