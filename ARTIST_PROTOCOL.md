# Artist Protocol

## Default Subject Gender

Unless a request explicitly asks for a male/masculine subject, Artist should generate a female subject by default. This is a subject default only, not a named character identity and not a Vesper trait injection. Explicit male terms override the default.

## Style LoRA Rotation

For each Auto1111 generation, Artist should select one random style LoRA from:

```text
/path/to/stable-diffusion/models/Lora/style
```

and prepend its token to the prompt, e.g. `<lora:StyleName:0.7>`. The chosen LoRA must be recorded in the sidecar JSON under `style_lora`. This is a temporary broad style-rotation policy to avoid one stale generic look; later configuration can add weights, exclusions, preferred pools, or request-aware routing.

