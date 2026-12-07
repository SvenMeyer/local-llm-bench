# Model profiles - one tuned config per model, shared by standalone serving and Unsloth Studio

Each `<name>.json` holds the best measured engine + parameters for one model (and the measurement it came from).

- `./serve.sh <name>` - start the tuned server (llama.cpp: llama-server built from the profile; strata: the profile's launcher).
  `./serve.sh <name> stop`, `./serve.sh <name> args` (print the command line only).
- `./studio-sync.py <name>` - write a llama.cpp profile into Unsloth Studio's per-model launch settings (studio.db, via
  Studio's own `set_model_override`; Studio must be closed). `--dry-run` shows the mapping, `--show` lists stored entries.
  Strata profiles are not Studio llama.cpp models: run `./serve.sh <name>` and add the URL under Settings > Connections.
- After a benchmark finds a better config, edit the profile, then re-run `studio-sync.py`.

Field map (profile -> Studio): ctx -> custom_context_length, kv -> kv_cache_dtype, parallel -> n_parallel,
n_cpu_moe/gpu_layers -> gpu_memory_mode=manual + n_cpu_moe/gpu_layers, vision:false -> disable_vision (vision:true + mmproj: serve.sh passes --mmproj; Studio finds the repo's mmproj itself),
extra_args -> llama_extra_args, spec -> extra args `--model-draft ... --spec-type ... --spec-draft-n-max ... -ctkd/-ctvd`
(Studio's own MTP field only finds drafters inside the model's repo; a drafter from another repo is dropped silently).
