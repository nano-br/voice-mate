"""Catalog of the downloadable model packs.

Every URL is pinned (commit, tag or release asset) and every file carries its size and SHA-256, so an install
is reproducible and verifiable. Standard library only: the tray app imports this package.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Final, Literal

PackId = Literal["core", "stt-pt-light", "stt-eu-light", "stt-quality", "stt-zh", "voice", "voice-pt"]

MARKER_NAME: Final = "installed.json"
VOICE_PACKS: Final[frozenset[PackId]] = frozenset({"voice", "voice-pt"})


@dataclass(frozen=True)
class PackFile:
    name: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class ExtractedFile:
    """A file that comes out of an archive: what to verify after extracting."""

    name: str
    size: int
    sha256: str


@dataclass(frozen=True)
class PackArchive:
    """A ``.tar.bz2`` download. ``members`` pairs the path inside the archive with the final file name."""

    url: str
    size: int
    sha256: str
    members: tuple[tuple[str, str], ...]
    extracted: tuple[ExtractedFile, ...]


@dataclass(frozen=True)
class ModelPack:
    id: PackId
    files: tuple[PackFile, ...]
    archive: PackArchive | None
    license: str
    license_url: str
    source_url: str
    memory_mb: int
    languages: tuple[str, ...]
    noncommercial: bool = False  # never picked automatically: the person has to choose it knowing that

    @property
    def download_bytes(self) -> int:
        return sum(f.size for f in self.files) + (self.archive.size if self.archive else 0)

    @property
    def expected(self) -> tuple[PackFile | ExtractedFile, ...]:
        """Every file an installed pack holds."""
        return (*self.files, *(self.archive.extracted if self.archive else ()))

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(f.name for f in self.expected)


_HF: Final = "https://huggingface.co"
_NGC: Final = "https://catalog.ngc.nvidia.com/orgs/nvidia/teams/nemo/models"


def _hf_files(repo: str, commit: str, files: Sequence[tuple[str, int, str]]) -> tuple[PackFile, ...]:
    return tuple(PackFile(name, f"{_HF}/{repo}/resolve/{commit}/{name}", size, sha) for name, size, sha in files)


_PT_REPO: Final = "csukuangfj/sherpa-onnx-nemo-transducer-stt_pt_fastconformer_hybrid_large_pc-int8"
_PARAKEET_REPO: Final = "csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
_SENSE_REPO: Final = "csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09"
_VOICE_REPO: Final = "csukuangfj2/sherpa-onnx-supertonic-3-tts-int8-2026-05-11"
_KITTEN_REPO: Final = "KittenML/kitten-tts-2-mini"
_EU_NAME: Final = "sherpa-onnx-nemo-fast-conformer-transducer-be-de-en-es-fr-hr-it-pl-ru-uk-20k-int8"
_WAKE: Final = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1"

_PARAKEET_LANGUAGES: Final = (
    "bg", "cs", "da", "de", "el", "en", "es", "et", "fi", "fr", "hr", "hu", "it",
    "lt", "lv", "mt", "nl", "pl", "pt", "ro", "ru", "sk", "sl", "sv", "uk",
)  # fmt: skip
_VOICE_LANGUAGES: Final = (
    "ar", "bg", "cs", "da", "de", "el", "en", "es", "et", "fi", "fr", "hi", "hr", "hu", "id", "it",
    "ja", "ko", "lt", "lv", "nl", "pl", "pt", "ro", "ru", "sk", "sl", "sv", "tr", "uk", "vi",
)  # fmt: skip

_ALL: Final[tuple[ModelPack, ...]] = (
    ModelPack(
        id="core",
        files=(
            PackFile(
                "silero_vad.onnx",
                "https://raw.githubusercontent.com/snakers4/silero-vad/v6.3/src/silero_vad/data/silero_vad.onnx",
                2204103,
                "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31",
            ),
            *_hf_files(
                "pipecat-ai/smart-turn-v3",
                "f766f81d3cfdf7737ac64aad813d91bbfd56bf93",
                (
                    (
                        "smart-turn-v3.2-cpu.onnx",
                        8679182,
                        "2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f",
                    ),
                ),
            ),
            PackFile(
                "melspectrogram.onnx",
                f"{_WAKE}/melspectrogram.onnx",
                1087958,
                "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
            ),
            PackFile(
                "embedding_model.onnx",
                f"{_WAKE}/embedding_model.onnx",
                1326578,
                "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f",
            ),
        ),
        archive=None,
        # openWakeWord's own wake words are non-commercial; the feature model used here is Google's, Apache-2.0.
        license="Silero VAD: MIT. Smart Turn: BSD-2-Clause. Google speech_embedding: Apache-2.0.",
        license_url="https://github.com/dscripka/openWakeWord#model-architecture",
        source_url="https://github.com/dscripka/openWakeWord",
        memory_mb=60,
        languages=(),
    ),
    ModelPack(
        id="stt-pt-light",
        files=_hf_files(
            _PT_REPO,
            "8f00b3b3689a0899c9a0fb84aaf28a534e104432",
            (
                ("encoder.int8.onnx", 131201478, "6765b0fbe07f9912b8cc6d330c6cf6a7f98473b08df4d6054c43295da9b48d69"),
                ("decoder.int8.onnx", 3382423, "cbb4384f315043caec22a44e76739cd727a24ff61e0045f9cacf42e4f5e937f6"),
                ("joiner.int8.onnx", 831155, "51cc441a2289bf281850106ebdc2d5226caa459fde1510f6f936cc94198369b5"),
                ("tokens.txt", 795, "c79cd022b6b04e090901e1acce380ad9476bb6a3694112199b835256bb079b9b"),
            ),
        ),
        archive=None,
        license="CC BY-NC 4.0 (non-commercial)",
        license_url="https://huggingface.co/nvidia/stt_pt_fastconformer_hybrid_large_pc",
        source_url=f"{_HF}/{_PT_REPO}",
        memory_mb=185,
        languages=("pt",),
        noncommercial=True,
    ),
    ModelPack(
        id="stt-eu-light",
        files=(),
        archive=PackArchive(
            url=f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{_EU_NAME}.tar.bz2",
            size=106546673,
            sha256="06072bad277f0f4c29cc866d7c62b0e47936da39afafeae453faa925025ccad6",
            members=tuple(
                (f"{_EU_NAME}/{n}", n)
                for n in ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")
            ),
            extracted=(
                ExtractedFile(
                    "encoder.int8.onnx", 131113588, "0d7bdc422e47f2d6d0f441f1a9e3c555590c6d027c8a2ff5a47dceab8c4ea9b9"
                ),
                ExtractedFile(
                    "decoder.int8.onnx", 4938903, "5d4284672cf653c886e7272b56a62729d588d42151c49218a34f5042fded2049"
                ),
                ExtractedFile(
                    "joiner.int8.onnx", 2397368, "7c166500bfa503a26a0e8ac7245da12be07298a92aa5a4b565a334ee6109d166"
                ),
                ExtractedFile("tokens.txt", 24057, "bc7068b51c00a995dd9562385768b45a9f8ca41fffa5cb11137bdbcc04e7f6f0"),
            ),
        ),
        license="NVIDIA NGC Terms of Use",
        license_url=f"{_NGC}/stt_multilingual_fastconformer_hybrid_large_pc",
        source_url="https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models",
        memory_mb=185,
        languages=("be", "de", "en", "es", "fr", "hr", "it", "pl", "ru", "uk"),
    ),
    ModelPack(
        id="stt-quality",
        files=_hf_files(
            _PARAKEET_REPO,
            "47ae16ffe8296c615b38407145d645adf5f9e8c0",
            (
                ("encoder.int8.onnx", 653312901, "269c3819b33395c9a85b68afa6378d76cb52ccb2f38cb9e657285c23e0a1ebe8"),
                ("decoder.int8.onnx", 11845274, "0222a86147299d4dee90edf95b6d13827edb42ad8b7c9cf0b2582f030937c0b5"),
                ("joiner.int8.onnx", 6355277, "cbd02f3696e9944970111fb439d9c3fd365a80374565f13f2b9c7007d253fc98"),
                ("tokens.txt", 93939, "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d"),
            ),
        ),
        archive=None,
        license="CC BY 4.0",
        license_url="https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3",
        source_url=f"{_HF}/{_PARAKEET_REPO}",
        memory_mb=725,
        languages=_PARAKEET_LANGUAGES,
    ),
    ModelPack(
        id="stt-zh",
        files=_hf_files(
            _SENSE_REPO,
            "355f4d4884d8afd08aef04b9007a8556d7b463b2",
            (
                ("model.int8.onnx", 237115547, "12ca1a2ae7ecf3e0019ef2822307ee0b5cadc9196569e379b4c4026f8205276d"),
                ("tokens.txt", 315894, "f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc"),
            ),
        ),
        archive=None,
        license="Apache-2.0 (WSYue-ASR fine-tune); base SenseVoiceSmall: FunASR Model License",
        license_url="https://github.com/modelscope/FunASR/blob/main/MODEL_LICENSE",
        source_url=f"{_HF}/{_SENSE_REPO}",
        memory_mb=250,
        languages=("zh", "en", "ja", "ko", "yue"),
    ),
    ModelPack(
        id="voice",
        files=_hf_files(
            _VOICE_REPO,
            "cca5a0e6c96e1d2c720986bf7e75fcc81dee3ae4",
            (
                (
                    "duration_predictor.int8.onnx",
                    3700147,
                    "c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db",
                ),
                (
                    "text_encoder.int8.onnx",
                    36416150,
                    "c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff",
                ),
                (
                    "vector_estimator.int8.onnx",
                    78400833,
                    "20cd86fa5c6effedfda0e7cffe5b0569ca401c440a0c3a1d72bf39286c0db3fd",
                ),
                ("vocoder.int8.onnx", 25991073, "e923d60f53f95eb1ce235f1dc33ec56d9c057823c96fa6f8acf98f32b0da6152"),
                ("tts.json", 8253, "42078d3aef1cd43ab43021f3c54f47d2d75ceb4e75f627f118890128b06a0d09"),
                ("unicode_indexer.bin", 262144, "8402ca48e5189a8950138580b0fff64db6f072f24ac07cd54ba8b2fbb9883b30"),
                ("voice.bin", 517168, "67d5209b0ee8ce6c74105ffbe12fe6a7628aea3b4ba2fcb308a4a67938a93ce8"),
                ("LICENSE", 1070, "0dfe0d0ba84416fe3879d9a34f4909d8d0137c78d1e95834177b0414ac096fa2"),
            ),
        ),
        archive=None,
        license="OpenRAIL-M (model weights); MIT (sample code)",
        license_url="https://huggingface.co/Supertone/supertonic-3/blob/main/LICENSE",
        source_url=f"{_HF}/{_VOICE_REPO}",
        memory_mb=420,
        languages=_VOICE_LANGUAGES,
    ),
    ModelPack(
        id="voice-pt",
        files=_hf_files(
            _KITTEN_REPO,
            "8e89ae2a718ee4bb893c67d67657e520e6112faf",
            (
                (
                    "kitten_tts_2_mini.onnx",
                    82711386,
                    "fa821c1cdd8f7fbfdbd5d1cae0a767673871d62696b85af7db059a9bd26b42d2",
                ),
                ("voices_pt.npz", 6792306, "83dc34bca3e2c454548d8d63cda7830aa22748cc1a0643fa5bdac445fe8f4f57"),
                ("voices_ja.npz", 2612432, "17293773d30660c39120541586451aa66c0a8e8b58590e38381e22dc1bf6d271"),
                ("vocab.json", 1324, "b007200ac2a7973ac25c509f8346815076b9d9f33758cb0bfe4de99e2f58f851"),
            ),
        ),
        archive=None,
        license="Apache-2.0",
        license_url="https://www.apache.org/licenses/LICENSE-2.0",
        source_url=f"{_HF}/{_KITTEN_REPO}",
        memory_mb=230,
        languages=("pt",),
    ),
)

PACKS: Final[Mapping[PackId, ModelPack]] = MappingProxyType({p.id: p for p in _ALL})


def pack_dir(root: Path, pack: PackId) -> Path:
    return root / pack


def pack_version(pack: ModelPack) -> str:
    """Fingerprint of the pack's files: a catalog update invalidates older installs."""
    listing = "\n".join(sorted(f"{f.name}:{f.size}:{f.sha256}" for f in pack.expected))
    return hashlib.sha256(listing.encode()).hexdigest()


def is_installed(root: Path, pack: PackId, *, catalog: Mapping[PackId, ModelPack] = PACKS) -> bool:
    """Instant check (marker and file sizes); contents were hashed at install time."""
    entry = catalog[pack]
    folder = pack_dir(root, pack)
    try:
        marker = json.loads((folder / MARKER_NAME).read_text(encoding="utf-8"))
        if not isinstance(marker, dict) or marker.get("version") != pack_version(entry):
            return False
        return all((folder / f.name).stat().st_size == f.size for f in entry.expected)
    except (OSError, ValueError):
        return False


def missing(root: Path, packs: Sequence[PackId], *, catalog: Mapping[PackId, ModelPack] = PACKS) -> tuple[PackId, ...]:
    return tuple(p for p in packs if not is_installed(root, p, catalog=catalog))
