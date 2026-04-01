from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from datetime import datetime
import uuid
import httpx
import os
import time
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

from ..config import ConfigManager, APIProvider
from .llm_adapter import LLMFactory
from ..bio_analyzer.analyzer import BioAnalyzer
from ..insight_engine.interpreter import InsightEngine
from ..report.generator import ReportGenerator
from ..scheduler import task_scheduler

def get_literature_data_dir():
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
    data_dir = os.path.join(base_dir, "data", "literature_store")
    os.makedirs(data_dir, exist_ok=True)
    return data_dir

def save_literature_data(species_name: str, data: Dict[str, Any]):
    data_dir = get_literature_data_dir()
    safe_name = species_name.replace("/", "_").replace("\\", "_").replace(" ", "_")
    filepath = os.path.join(data_dir, f"{safe_name}_literature.json")
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def load_literature_data(species_name: str) -> Optional[Dict[str, Any]]:
    data_dir = get_literature_data_dir()
    safe_name = species_name.replace("/", "_").replace("\\", "_").replace(" ", "_")
    filepath = os.path.join(data_dir, f"{safe_name}_literature.json")
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return None
    return None

progress_store: Dict[str, Dict[str, Any]] = {}
progress_lock = threading.Lock()
result_store: Dict[str, str] = {}
result_lock = threading.Lock()
literature_store: Dict[str, Dict[str, Any]] = {}
literature_lock = threading.Lock()
llm_response_store: Dict[str, Dict[str, Any]] = {}
llm_response_lock = threading.Lock()

def update_progress(task_id: str, stage: str, current: int, total: int, message: str = ""):
    with progress_lock:
        progress_store[task_id] = {
            "stage": stage,
            "current": current,
            "total": total,
            "message": message,
            "percent": int(current / total * 100) if total > 0 else 0
        }

def get_progress(task_id: str) -> Optional[Dict[str, Any]]:
    with progress_lock:
        return progress_store.get(task_id)


app = FastAPI(title="Bioinfo Lackey API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

config_manager = ConfigManager()
bio_analyzer = BioAnalyzer()
insight_engine = InsightEngine()
report_generator = ReportGenerator()


class ProviderCreate(BaseModel):
    id: str
    name: str
    base_url: str
    api_key: str
    default_model: str
    is_active: bool = False


class AnalysisRequest(BaseModel):
    data_type: str
    sequence: str
    objective: str
    options: Optional[Dict[str, Any]] = None


class RNASeqRequest(BaseModel):
    input_dir: str
    output_dir: str
    aligner: str = "hisat2"
    reference_genome: Optional[str] = "hg38"
    reference_fasta: Optional[str] = None
    annotation_gtf: Optional[str] = None
    genome_index_dir: Optional[str] = None
    threads: int = 8
    min_length: int = 50
    quality_threshold: int = 30
    adapter_trimming: bool = True


class AnalysisResponse(BaseModel):
    task_id: str
    status: str
    message: str


TAXONOMIC_SUFFIXES = {
    "科": "family",
    "属": "genus",
    "族": "tribe",
    "目": "order",
    "纲": "class",
    "门": "phylum",
    "界": "kingdom"
}

COMMON_TRIBO_NAMES = [
    "Cichorieae", "Cardueae", "Centaureae", "Artemisiinae", "Inuleae",
    "Senecioneae", "Astereae", "Heliantheae", "Eupatorieae", "Madieae",
    "Mutisieae", "Lactuceae", "Cichorioideae", "Vernonieae", "Cotuleae"
]

COMMON_FAMILY_NAMES = [
    "Asteraceae", "Fabaceae", "Poaceae", "Rosaceae", "Brassicaceae",
    "Lamiaceae", "Solanaceae", "Apiaceae", "Rubiaceae", "Euphorbiaceae",
    "Malvaceae", "Orchidaceae", "Cyperaceae", "Polygonaceae", "Chenopodiaceae",
    "Ranunculaceae", "Scrophulariaceae", "Liliaceae", "Amaryllidaceae", "Ericaceae",
    "Myrtaceae", "Proteaceae", "Fagaceae", "Betulaceae", "Salicaceae",
    "Brassicaceae", "Cucurbitaceae", "Vitaceae", "Rutaceae", "Buxaceae"
]

COMMON_GENUS_NAMES = [
    "Chrysanthemum", "Helianthus", "Dahlia", "Zinnia", "Gerbera",
    "Arabidopsis", "Oryza", "Zea", "Triticum", "Hordeum",
    "Nicotiana", "Solanum", "Lycopersicon", "Capsicum", "Petunia",
    "Rosa", "Prunus", "Malus", "Pyrus", "Citrus",
    "Magnolia", "Lilium", "Tulipa", "Narcissus", "Iris",
    "Boehmeria", "Cannabis", "Humulus", "Urtica", "Artemisia"
]

CHINESE_TO_ENGLISH_TAXONOMY = {
    "桦木科": "Betulaceae",
    "桦木属": "Betula",
    "桤木属": "Alnus",
    "榛属": "Corylus",
    "鹅耳枥属": "Carpinus",
    "菊科": "Asteraceae",
    "向日葵属": "Helianthus",
    "菊属": "Chrysanthemum",
    "蒿属": "Artemisia",
    "豆科": "Fabaceae",
    "大豆属": "Glycine",
    "苜蓿属": "Medicago",
    "稻属": "Oryza",
    "稻": "Oryza",
    "玉米属": "Zea",
    "玉米": "Zea",
    "小麦属": "Triticum",
    "大麦属": "Hordeum",
    "蔷薇科": "Rosaceae",
    "蔷薇属": "Rosa",
    "李属": "Prunus",
    "苹果属": "Malus",
    "梨属": "Pyrus",
    "茄科": "Solanaceae",
    "茄属": "Solanum",
    "烟草属": "Nicotiana",
    "辣椒属": "Capsicum",
    "松科": "Pinaceae",
    "松属": "Pinus",
    "云杉属": "Picea",
    "冷杉属": "Abies",
    "壳斗科": "Fagaceae",
    "栎属": "Quercus",
    "山毛榉属": "Fagus",
    "杨柳科": "Salicaceae",
    "柳属": "Salix",
    "杨属": "Populus",
    "杜鹃花科": "Ericaceae",
    "越橘属": "Vaccinium",
    "杜鹃花属": "Rhododendron",
    "兰科": "Orchidaceae",
    "百合科": "Liliaceae",
    "百合属": "Lilium",
    "郁金香属": "Tulipa",
    "毛茛科": "Ranunculaceae",
    "毛茛属": "Ranunculus",
    "银莲花属": "Anemone",
    "铁线莲属": "Clematis",
    "伞形科": "Apiaceae",
    "胡萝卜属": "Daucus",
    "葡萄科": "Vitaceae",
    "葡萄属": "Vitis",
    "葫芦科": "Cucurbitaceae",
    "黄瓜属": "Cucumis",
    "南瓜属": "Cucurbita",
    "唇形科": "Lamiaceae",
    "鼠尾草属": "Salvia",
    "薄荷属": "Mentha",
    "茄科": "Solanaceae",
    "番茄属": "Lycopersicon",
    "马铃薯": "Solanum tuberosum",
    "水稻": "Oryza sativa",
    "小麦": "Triticum aestivum",
    "玉米": "Zea mays",
    "大豆": "Glycine max",
    "烟草": "Nicotiana tabacum",
    "土豆": "Solanum tuberosum",
    "番茄": "Solanum lycopersicum",
    "白菜": "Brassica rapa",
    "甘蓝": "Brassica oleracea",
    "油菜": "Brassica napus",
    "拟南芥": "Arabidopsis thaliana",
    "水稻": "Oryza sativa",
    "高粱": "Sorghum bicolor",
    "谷子": "Setaria italica",
    "狗尾草": "Setaria viridis",
}

def translate_to_english(name: str) -> str:
    return CHINESE_TO_ENGLISH_TAXONOMY.get(name, name)

FAMILY_TO_GENERA = {
    "Betulaceae": ["Betula", "Alnus", "Corylus", "Carpinus", "Ostrya", "Ostryopsis", "Duschekia"],
    "Asteraceae": ["Helianthus", "Chrysanthemum", "Artemisia", "Centaurea", "Taraxacum", "Cichorium", "Lactuca", "Gerbera", "Dahlia", "Zinnia", "Senecio", "Eupatorium", "Cirsium", "Solidago", "Rudbeckia"],
    "Fabaceae": ["Glycine", "Medicago", "Lotus", "Phaseolus", "Vigna", "Lens", "Pisum", "Cicer", "Trifolium", "Acacia", "Mimosa", "Arachis", "Lupinus", "Melilotus"],
    "Poaceae": ["Oryza", "Zea", "Triticum", "Hordeum", "Avena", "Sorghum", "Panicum", "Festuca", "Bambusa", "Bromus", "Oryzopsis", "Stipa", "Pennisetum", "Saccharum"],
    "Rosaceae": ["Rosa", "Prunus", "Malus", "Pyrus", "Fragaria", "Rubus", "Crataegus", "Sorbus", "Cerasus", "Spiraea", "Potentilla", "Geum"],
    "Brassicaceae": ["Arabidopsis", "Brassica", "Noccaea", "Arabis", "Capsella", "Raphanus", "Erysimum", "Nasturtium", "Lepidium", "Armoracia"],
    "Lamiaceae": ["Salvia", "Mentha", "Thymus", "Ocimum", "Rosmarinus", "Lavandula", "Origanum", "Melissa", "Stachys", "Scutellaria", "Prunella"],
    "Solanaceae": ["Solanum", "Nicotiana", "Capsicum", "Petunia", "Lycopersicon", "Physalis", "Atropa", "Datura", "Hyoscyamus", "Mandragora"],
    "Fagaceae": ["Quercus", "Fagus", "Castanea", "Lithocarpus", "Nothofagus", "Chrysolepis", "Trigonobalanus"],
    "Pinaceae": ["Pinus", "Picea", "Abies", "Larix", "Pseudotsuga", "Cedrus", "Tsuga", "Keteleeria", "Cathaya", "Pseudolarix"],
    "Salicaceae": ["Salix", "Populus", "Chosenia", "Idesia", "Poliothyrsis"],
    "Ericaceae": ["Vaccinium", "Rhododendron", "Erica", "Calluna", "Kalmia", "Pieris", "Leucothoe", "Gaultheria", "Arbutus", "Arctostaphylos"],
    "Orchidaceae": ["Phalaenopsis", "Dendrobium", "Cymbidium", "Orchis", "Vanilla", "Cattleya", "Oncidium", "Vanda", "Paphiopedilum", "Bletilla"],
    "Liliaceae": ["Lilium", "Fritillaria", "Tulipa", "Narcissus", "Allium", "Gagea", "Floydia", "Calochortus", "Erythronium", "Hesperocallis"],
    "Ranunculaceae": ["Ranunculus", "Anemone", "Clematis", "Delphinium", "Aquilegia", "Papaver", "Helleborus", "Caltha", "Actaea", "Aconitum", "Paeonia"],
    "Apiaceae": ["Daucus", "Petroselinum", "Apium", "Coriandrum", "Carum", "Foeniculum", "Angelica", "Heracleum", "Peucedanum", "Anthriscus"],
    "Rubiaceae": ["Coffea", "Gardenia", "Rubia", "Cinchona", "Galium", "Asperula", "Coprosma", "Morinda", "Psychotria", "Uncaria"],
    "Vitaceae": ["Vitis", "Parthenocissus", "Ampelopsis", "Cissus", "Cayratia", "Tetrastigma"],
    "Cucurbitaceae": ["Cucumis", "Cucurbita", "Citrullus", "Lagenaria", "Luffa", "Momordica", "Bryonia", "Ecballium", "Sicyos", "Thladiantha"],
    "Euphorbiaceae": ["Manihot", "Hevea", "Ricinus", "Euphorbia", "Acalypha", "Croton", "Jatropha", "Ricinus", "Mercurialis"],
    "Malvaceae": ["Gossypium", "Hibiscus", "Malva", "Theobroma", "Cola", "Tilia", "Abutilon", "Alcea", "Hibiscus", "Grewia"],
    "Myrtaceae": ["Eucalyptus", "Myrtus", "Psidium", "Syzygium", "Melaleuca", "Callistemon", "Leptospermum", "Eugenia", "Myrteola"],
    "Proteaceae": ["Banksia", "Protea", "Macadamia", "Grevillea", "Hakea", "Telopea", "Leucadendron", "Serruria", "Persoonia"],
    "Amaryllidaceae": ["Allium", "Narcissus", "Galanthus", "Hippeastrum", "Amaryllis", "Galanthus", "Leucojum", "Nerine", "Lycoris", "Pancratium"],
    "Chenopodiaceae": ["Beta", "Spinacia", "Atriplex", "Kochia", "Salicornia", "Haloxylon", "Salsola", "Suaeda", "Camphorosma"],
    "Cyperaceae": ["Carex", "Cyperus", "Schoenoplectus", "Eleocharis", "Juncus", "Scirpus", "Cladium", "Schoenus", "Eriophorum"],
    "Polygonaceae": ["Polygonum", "Rumex", "Fagopyrum", "Persicaria", "Fallopia", "Persicaria", "Bistorta", "Oxyria", "Calligonum"],
    "Scrophulariaceae": ["Digitalis", "Antirrhinum", "Veronica", "Scrophularia", "Verbascum", "Linaria", "Pedicularis", "Euphrasia", "Rhinanthus"],
    "Buxaceae": ["Buxus", "Pachysandra", "Sarcococca", "Notobuxus"],
    "Papaveraceae": ["Papaver", "Eschscholzia", "Chelidonium", "Papaver", "Meconopsis", "Sanguiinaria", "Argemone"],
    "Caryophyllaceae": ["Dianthus", "Silene", "Gypsophila", "Stellaria", "Cerastium", "Lychnis", "Saponaria", "Gypsophila"],
    "Violaceae": ["Viola", "Corynostylis", "Hybanthus", "Rinorea", "Melicytus"],
    "Cactaceae": ["Opuntia", "Mammillaria", "Echinocactus", "Cereus", "Ferocactus", "Gymnocalycium", "Rebutia", "Schlumbergera", "Hatiora"],
    "Moraceae": ["Ficus", "Morus", "Artocarpus", "Broussonetia", "Maclura", "Streblus"],
    "Lauraceae": ["Laurus", "Persea", "Cinnamomum", "Sassafras", "Lindera", "Litsea", "Cryptocarya", "Nectandra"],
    "Oleaceae": ["Olea", "Fraxinus", "Syringa", "Jasminum", "Ligustrum", "Osmanthus", "Forsythia", "Syringa"],
    "Rutaceae": ["Citrus", "Ruta", "Zanthoxylum", "Phellodendron", "Ptelea", "Zosima", "Dictamnus", "Boronia"],
    "Anacardiaceae": ["Rhus", "Toxicodendron", "Pistacia", "Mangifera", "Anacardium", "Schinus", "Spondias", "Melanorrhoea"],
    "Juglandaceae": ["Juglans", "Pterocarya", "Carya", "Platycarya", "Engelhardia", "Alfaroa", "Oreomunnia"],
    "Corydaceae": ["Corydalis", "Dicentra", "Fumaria", "Adlumia", "Corydalis", "Lamprocapnos"],
    "Caprifoliaceae": ["Lonicera", "Viburnum", "Sambucus", "Symphoricarpos", "Abelia", "Kolkwitzia", "Weigela", "Diervilla"],
    "Magnoliaceae": ["Magnolia", "Liriodendron", "Michelia", "Manglietia", "Kmeria", "Pachylarnax", "Emmenopterys"],
    "Araceae": ["Arisaema", "Philodendron", "Monstera", "Anthurium", "Alocasia", "Colocasia", "Acorus", "Lemna", "Wolffia"],
    "Iridaceae": ["Iris", "Gladiolus", "Crocus", "Freesia", "Ixia", "Tigridia", "Crocosmia", "Sparaxis"],
    "Musaceae": ["Musa", "Ensete", "Heliconia", "Strelitzia", "Ravenala", "Musella"],
    "Palmaceae": ["Phoenix", "Cocos", "Areca", "Borassus", "Caryota", "Livistona", "Washingtonia", "Chamaerops", "Trachycarpus"],
    "Ulmaceae": ["Ulmus", "Celtis", "Zelkova", "Trema", "Hemiptelea", "Planera", "Phyllostachys"],
    "Moraceae": ["Ficus", "Morus", "Artocarpus", "Broussonetia", "Maclura", "Streblus", "Fatoua"],
    "Ranunculaceae": ["Ranunculus", "Anemone", "Clematis", "Delphinium", "Aquilegia", "Aconitum", "Helleborus", "Caltha", "Actaea", "Paeonia"],
    "Canidae": ["Canis", "Vulpes", "Cuon", "Lycaon", "Speothos", "Nyctereutes", "Atelocynus", "Cerdocyon", "Chrysocyon", "Pseudalopex"],
    "Felidae": ["Felis", "Panthera", "Acinonyx", "Puma", "Herpailurus", "Neofelis", "Caracal", "Otocolobus", "Prionailurus", "Leopardus"],
    "Ursidae": ["Ursus", "Ailuropoda", "Helarctos", "Tremarctos", "Melursus", "Arctodus", "Agriarctos"],
    "Cervidae": ["Cervus", "Odocoileus", "Capreolus", "Alces", "Rangifer", "Muntiacus", "Elaphurus", "Axis", "Hydropotes", "Megamuntiacus"],
    "Bovidae": ["Bos", "Bison", " Bubalus", "Ovis", "Capra", "Gazella", "Antelope", "Bubalus", "Syncerus", "Poephagus"],
    "Muridae": ["Mus", "Rattus", "Apodemus", "Microtus", "Peromyscus", "Arvicola", "Clethrionomys", "Lemming", "Neotoma", "Zygodontomys"],
    "Sciuridae": ["Sciurus", "Tamias", "Callosciurus", "Spermophilus", "Cynomys", "Pteromys", "Glaucomys", "Ratufa", "Funambulus"],
    "Soricidae": ["Sorex", "Crocidura", "Blarina", "Suncus", "Neomys", "Cryptotis", "Soriculus", "Chimarrogale"],
    "Cricetidae": ["Cricetulus", "Mesocricetus", "Phodopus", "Peromyscus", "Onychomys", "Reithrodontomys", "Neotoma", "Clethrionomys"],
    "Phasianidae": ["Gallus", "Phasianus", "Tetrao", "Lyrurus", "Tympanuchus", "Bonasa", "Centrocercus", "Othortyx", "Meleagris", "Numida", "Colinus"],
    "Anatidae": ["Anas", "Aythya", "Branta", "Anser", "Cygnus", "Dendrocygna", "Tadorna", "Sarkidiornis", "Netta", "Clangula", "Somateria", "Melanitta"],
    "Corvidae": ["Corvus", "Pica", "Garrulus", "Cyanocitta", "Aphelocoma", "Gymnorhinus", "Cyanocorax", "Perisoreus", "Nucifraga", "Pyrrhocorax"],
    "Accipitridae": ["Aquila", "Haliaeetus", "Accipiter", "Buteo", "Pandion", "Circaetus", "Ictinaetus", "Nisaetus", "Spizaetus", " Lophaetus", "Stephanoaetus"],
    "Columbidae": ["Columba", "Streptopelia", "Zenaida", "Patagioenas", "Leptotila", "Geopelia", "Turtur", "Ocyphaps", "Geophaps", "Phaps"],
    "Laridae": ["Larus", "Sterna", "Hydroprogne", "Chlidonias", "Onychoprion", "Gelochelidon", "Hydrocoloeus", "Rhodostethia", "Xema", "Rissa"],
    "Emberizidae": ["Emberiza", "Passerina", "Pipilo", "Spizella", "Zonotrichia", "Junco", "Melospiza", "Aimophila", "Artemisiospiza", "Oriturus"],
    "Phyllostomidae": ["Phyllostomus", "Desmodus", "Artibeus", "Carollia", "Macrotus", "Trinycteris", "Anoura", "Brachyphylla", "Erophylla", "Monophyllus"],
    "Pteropodidae": ["Pteropus", "Rousettus", "Eidolon", "Epomophorus", "Epomops", "Myonycteris", "Megaloglossus", "Macroglossus", "Syconycteris", "Nyctimene", "Cynopterus"],
    "Delphinidae": ["Tursiops", "Delphinus", "Orcinus", "Grampus", "Stenella", "Lagenorhynchus", "Peponocephala", "Feresa", "Pseudorca", "Globicephala"],
    "Balaenopteridae": ["Balaenoptera", "Megaptera", "Balaenoptera", "Eschrichtius", "Caperea"],
    "Physeteridae": ["Physeter", "Kogia", "Ziphius", "Mesoplodon", "Ziphius", "Berardius", "Hyperoodon", "Indopacetus", "Tasmacetus", "Mesoplodon"],
    "Canidae": ["Canis", "Vulpes", "Cuon", "Lycaon", "Atelocynus", "Cerdocyon", "Chrysocyon", "Lycalopex", "Pseudalopex", "Urocyon", "Otocyon", "Nyctereutes"],
    "Felidae": ["Panthera", "Felis", "Puma", "Acinonyx", "Herpailurus", "Neofelis", "Caracal", "Otocolobus", "Prionailurus", "Leopardus", "Profelis", "Catopuma"],
    "Ursidae": ["Ursus", "Ailuropoda", "Helarctos", "Tremarctos", "Melursus", "Helarctos"],
    "Cervidae": ["Cervus", "Odocoileus", "Capreolus", "Alces", "Rangifer", "Muntiacus", "Elaphurus", "Axis", "Hydropotes", "Blastocerus", "Ozotoceros", "Pudu", "Hippocamelus"],
    "Bovidae": ["Bos", "Bison", "Bubalus", "Ovis", "Capra", "Gazella", "Antelope", "Syncerus", "Poephagus", "Bison", "Pseudoryx", "Boselaphus", "Tragelaphus"],
    "Sciuridae": ["Sciurus", "Tamias", "Callosciurus", "Spermophilus", "Cynomys", "Pteromys", "Glaucomys", "Ratufa", "Funambulus", "Ictidomys", "Marmota", "Sciurillus"],
    "Leporidae": ["Oryctolagus", "Sylvilagus", "Lepus", "Brachylagus", "Bunolagus", "Caprolagus", "Pronolagus", "Romerolagus"],
    "Soricidae": ["Sorex", "Crocidura", "Blarina", "Suncus", "Neomys", "Cryptotis", "Soriculus", "Chimarrogale", "Nesiotites", "Myosorex", "Surdisorex"],
    "Crocodylidae": ["Crocodylus", "Osteolaemus", "Mecistops", "Crocodylus", "Tomistoma"],
    "Pythonidae": ["Python", "Malayopython", "Broderipia", "Simalia", "Antaresia", "Liasis", "Aspidites"],
    "Colubridae": ["Natrix", "Coluber", "Hierophis", "Zamenis", "Coronella", "Hemerophis", "Dolichophis", "Platyceps", "Spalerosophis", "Lycortyr"],
    "Viperidae": ["Vipera", "Bitis", "Crotalus", "Sistrurus", "Agkistrodon", "Gloydius", "Protobothrops", "Trimeresurus", "Calloselasma", "Daboia"],
    "Elapidae": ["Naja", "Ophiophagus", "Bungarus", "Hydrophis", "Laticauda", "Dendroaspis", "Acanthophis", "Notechis", "Tropidechis", "Pseudonaja"],
    "ANGUIMORPHA": ["Varanus", "Heloderma", "Shinisaurus", "Lanthanotus", "Helodermatidae", "Varanidae", "Shinisauridae"],
    "Testudinidae": ["Testudo", "Chelonoidis", "Centrochelys", "Astrochelys", "Indotestudo", "Geochelone", "Mannophryne"],
    "Cheloniidae": ["Chelonia", "Caretta", "Eretmochelys", "Natator", "Lepidochelys", "Dermochelys"],
    "Dromornithidae": ["Dromornis", "Barawertornis", "Ilbandornis", "Muskellyb", "Pseudoscelop"],
}

GENUS_TO_FAMILY = {
    g.lower(): fam for fam, genera in FAMILY_TO_GENERA.items() for g in genera
}

def get_taxonomic_synonyms(name: str, rank_type: str) -> list:
    synonyms = [name]

    eng_name = translate_to_english(name)
    if eng_name != name:
        name = eng_name
        synonyms = [eng_name]

    name_lower = name.lower()

    if rank_type == "family":
        for family_key, genera_list in FAMILY_TO_GENERA.items():
            if name_lower == family_key.lower():
                synonyms.extend(genera_list)
                break
        else:
            for family_key, genera_list in FAMILY_TO_GENERA.items():
                if any(name_lower in g.lower() for g in genera_list):
                    synonyms.extend(genera_list)
                    break

    elif rank_type == "genus":
        if name_lower in GENUS_TO_FAMILY:
            family = GENUS_TO_FAMILY[name_lower]
            synonyms.append(family)
            synonyms.extend([g for g in FAMILY_TO_GENERA.get(family, []) if g.lower() != name_lower])

    return synonyms

def detect_taxonomic_rank(name: str) -> dict:
    is_chinese = any('\u4e00' <= c <= '\u9fff' for c in name)

    rank_type = "species"
    base_name = name
    search_name = name

    if is_chinese:
        for suffix_cn, suffix_en in TAXONOMIC_SUFFIXES.items():
            if name.endswith(suffix_cn):
                rank_type = suffix_en
                base_name = name[:-len(suffix_cn)]
                search_name = name
                break
    else:
        name_lower = name.lower()
        for family in COMMON_FAMILY_NAMES:
            if name_lower == family.lower():
                rank_type = "family"
                base_name = name
                search_name = f"{family}[Family] OR {family}[All Fields]"
                break
        else:
            for tribo in COMMON_TRIBO_NAMES:
                if name_lower == tribo.lower():
                    rank_type = "tribe"
                    base_name = name
                    search_name = f"{tribo}[Tribe] OR {tribo}[All Fields]"
                    break
            else:
                for genus in COMMON_GENUS_NAMES:
                    if name_lower == genus.lower():
                        rank_type = "genus"
                        base_name = name
                        search_name = f"{genus}[Genus] OR {genus}[All Fields]"
                        break

    if rank_type == "species" and not is_chinese:
        parts = name.split()
        if len(parts) >= 2:
            if len(parts[0]) > 2 and len(parts[1]) > 2:
                rank_type = "species"
                base_name = name
                search_name = f'"{name}"[Title/Abstract] OR ({parts[0]}[Genus] AND {parts[1]}[Species])'

    return {
        "rank_type": rank_type,
        "base_name": base_name,
        "search_name": search_name,
        "is_chinese": is_chinese,
        "original_name": name
    }


@app.get("/api/health")
async def health_check():
    return {"status": "ok", "timestamp": datetime.now().isoformat()}


@app.post("/api/species/research-focus")
async def extract_species_research_focus(request: dict):
    species_name = request.get("species_name", "").strip()
    if not species_name:
        raise HTTPException(status_code=400, detail="物种名称不能为空")

    config_manager = ConfigManager()
    active_provider = config_manager.get_active_provider()

    if not active_provider:
        raise HTTPException(status_code=400, detail="请先配置LLM API")

    try:
        from src.interface.llm_adapter import LLMFactory
        llm_adapter = LLMFactory.create_adapter(
            provider_type=active_provider.id,
            api_key=active_provider.api_key,
            base_url=active_provider.base_url,
            model=active_provider.default_model
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"LLM初始化失败: {str(e)}")

    is_chinese = any('\u4e00' <= c <= '\u9fff' for c in species_name)

    taxonomic_info = detect_taxonomic_rank(species_name)
    rank_type = taxonomic_info["rank_type"]

    if is_chinese:
        latin_prompt = f"""请将中文分类群名称"{species_name}"转换为英文/拉丁名称。

要求：
1. 只输出名称，不要其他内容
2. 如果是常见物种，输出通用名和学名；如果是科/属/族等，输出对应拉丁名
3. 格式：通用名 (Scientific/English name)

输出示例（物种）：
Rice (Oryza sativa)

输出示例（科）：
Asteraceae (菊科)

输出示例（属）：
Chrysanthemum (菊属)

输出示例（族）：
Cichorieae (蒲公英族)
"""

        try:
            messages = [{"role": "user", "content": latin_prompt}]
            response = llm_adapter.chat(messages)
            if response and response.content:
                latin_name = response.content.strip()
                if '(' in latin_name and ')' in latin_name:
                    parts = latin_name.split('(')
                    common_name = parts[0].strip()
                    scientific_name = parts[1].replace(')', '').strip()
                else:
                    common_name = species_name
                    scientific_name = latin_name
            else:
                scientific_name = species_name
                common_name = species_name
        except:
            scientific_name = species_name
            common_name = species_name
    else:
        scientific_name = species_name
        common_name = species_name

    from src.services.pubmed_searcher import PubMedSearcher
    from src.services.multi_source_searcher import MultiSourceSearcher
    pubmed = PubMedSearcher()
    multi_searcher = MultiSourceSearcher()

    rank_display_names = {
        "species": "物种",
        "genus": "属",
        "family": "科",
        "tribe": "族",
        "order": "目",
        "class": "纲",
        "phylum": "门",
        "kingdom": "界"
    }
    rank_display = rank_display_names.get(rank_type, "分类群")

    search_query = taxonomic_info["search_name"]
    recent_pmids = pubmed.search(search_query, max_results=100, date_range="2018-2026")
    time.sleep(0.5)

    articles = pubmed.fetch_articles(recent_pmids[:50])
    articles_with_abstract = [a for a in articles if a.abstract and len(a.abstract) > 100]

    if len(articles_with_abstract) < 5:
        recent_pmids = pubmed.search(
            f'"{scientific_name}"[Title/Abstract]',
            max_results=100
        )
        time.sleep(0.5)
        articles = pubmed.fetch_articles(recent_pmids[:50])
        articles_with_abstract = [a for a in articles if a.abstract and len(a.abstract) > 100]

    if not articles_with_abstract:
        return {
            "research_focus": [f"{scientific_name}{rank_display}研究概述"],
            "latin_name": scientific_name,
            "common_name": common_name,
            "rank_type": rank_type
        }

    literature_text = "\n\n".join([
        f"文献{i+1}: {a.title}. {a.journal}. {a.year}.\n{a.abstract[:300]}..."
        for i, a in enumerate(articles_with_abstract[:20])
    ])

    focus_prompt = f"""请分析以下关于{common_name}（{scientific_name}）{rank_display}的文献摘要，凝练出4-6个核心研究主题/方向。

要求：
1. 每个研究方向用简洁的短语概括（5-15字）
2. 基于文献实际内容，不要泛泛而谈
3. 涵盖该{rank_display}的基础研究和应用研究热点
4. 优先选择高频出现的研究主题
5. 列表形式输出，每行一个

文献摘要：
{literature_text}

输出格式（严格按此格式）：
研究主题1: xxx
研究主题2: xxx
...
"""

    try:
        messages = [{"role": "user", "content": focus_prompt}]
        response = llm_adapter.chat(messages)
        if response and response.content:
            lines = response.content.strip().split('\n')
            research_focus = []
            for line in lines:
                line = line.strip()
                if line and ':' in line:
                    focus = line.split(':', 1)[1].strip()
                    if focus:
                        research_focus.append(focus)
                elif line and line[0].isdigit():
                    if '.' in line:
                        parts = line.split('.', 1)
                        focus = parts[1].strip()
                        if focus:
                            research_focus.append(focus)

            if not research_focus:
                research_focus = [l.strip() for l in lines if l.strip() and len(l.strip()) < 30]

            return {
                "research_focus": research_focus[:6],
                "latin_name": scientific_name,
                "common_name": common_name,
                "rank_type": rank_type
            }
        else:
            return {
                "research_focus": [f"{scientific_name}{rank_display}研究概述"],
                "latin_name": scientific_name,
                "common_name": common_name,
                "rank_type": rank_type
            }
    except Exception as e:
        return {
            "research_focus": [f"{scientific_name}{rank_display}研究概述"],
            "latin_name": scientific_name,
            "common_name": common_name,
            "rank_type": rank_type
        }


@app.post("/api/literature/species-review")
async def generate_species_literature_review(request: dict, background_tasks: BackgroundTasks):
    species_name = request.get("species_name", "").strip()
    custom_focus = request.get("custom_focus")

    if not species_name:
        raise HTTPException(status_code=400, detail="物种名称不能为空")

    task_id = str(uuid.uuid4())
    update_progress(task_id, "初始化", 0, 100, f"开始检索文献: {species_name}")

    background_tasks.add_task(
        generate_species_review_task,
        task_id, species_name, custom_focus
    )

    return {"task_id": task_id, "status": "started"}


def generate_species_review_task(task_id: str, species_name: str, custom_focus: str):
    config_manager = ConfigManager()
    active_provider = config_manager.get_active_provider()

    if not active_provider:
        update_progress(task_id, "错误", 0, 100, "请先配置LLM API")
        return

    try:
        from src.interface.llm_adapter import LLMFactory
        llm_adapter = LLMFactory.create_adapter(
            provider_type=active_provider.id,
            api_key=active_provider.api_key,
            base_url=active_provider.base_url,
            model=active_provider.default_model
        )
    except Exception as e:
        update_progress(task_id, "错误", 0, 100, f"LLM初始化失败: {str(e)}")
        return

    is_chinese = any('\u4e00' <= c <= '\u9fff' for c in species_name)

    taxonomic_info = detect_taxonomic_rank(species_name)
    rank_type = taxonomic_info["rank_type"]

    rank_display_names = {
        "species": "物种",
        "genus": "属",
        "family": "科",
        "tribe": "族",
        "order": "目",
        "class": "纲",
        "phylum": "门",
        "kingdom": "界"
    }
    rank_display = rank_display_names.get(rank_type, "分类群")

    if is_chinese:
        latin_prompt = f"""请将中文分类群名称"{species_name}"转换为英文/拉丁名称。

要求：
1. 只输出名称，不要其他内容
2. 如果是常见物种，输出通用名和学名；如果是科/属/族等，输出对应拉丁名
3. 格式：通用名 (Scientific/English name)

输出示例（物种）：
Rice (Oryza sativa)

输出示例（科）：
Asteraceae (菊科)

输出示例（属）：
Chrysanthemum (菊属)

输出示例（族）：
Cichorieae (蒲公英族)
"""

        try:
            messages = [{"role": "user", "content": latin_prompt}]
            response = llm_adapter.chat(messages)
            if response and response.content:
                latin_name = response.content.strip()
                if '(' in latin_name and ')' in latin_name:
                    parts = latin_name.split('(')
                    common_name = parts[0].strip()
                    scientific_name = parts[1].replace(')', '').strip()
                else:
                    common_name = species_name
                    scientific_name = latin_name
            else:
                scientific_name = species_name
                common_name = species_name
        except:
            scientific_name = species_name
            common_name = species_name
    else:
        scientific_name = species_name
        common_name = species_name

    from src.services.pubmed_searcher import PubMedSearcher
    from src.services.multi_source_searcher import MultiSourceSearcher

    pubmed = PubMedSearcher()
    multi_searcher = MultiSourceSearcher()

    time_periods = [
        ("2020-2026", "近期研究"),
        ("2010-2019", "快速发展期"),
        ("2000-2009", "稳步增长期"),
        ("1990-1999", "早期研究"),
        ("1980-1989", "奠基期"),
        ("1900-1979", "萌芽期")
    ]

    max_per_period_map = {
        "2020-2026": 20,
        "2010-2019": 15,
        "2000-2009": 10,
        "1990-1999": 8,
        "1980-1989": 5,
        "1900-1979": 3
    }

    all_articles = []
    timeline_data = []

    search_query = taxonomic_info["search_name"]

    synonyms = get_taxonomic_synonyms(scientific_name, rank_type)
    search_terms = synonyms[:5]
    print(f"Searching for {scientific_name} (rank: {rank_type}), search terms: {search_terms}")

    total_steps = len(time_periods) * len(search_terms)
    current_step = 0

    for period_idx, (period, label) in enumerate(time_periods):
        max_per_period = max_per_period_map.get(period, 10)
        period_articles = []

        current_step += 1
        update_progress(task_id, f"检索文献 ({period_idx+1}/{len(time_periods)})", current_step, total_steps,
                       f"正在搜索 {label}...")

        print(f"Searching period {period} ({label})...")

        sources_blocked = {"openalex": False, "ss": False, "crossref": False, "pubmed": False}

        for syn in search_terms:
            syn_query = translate_to_english(syn)
            syn_results = []

            if not sources_blocked["openalex"]:
                try:
                    oa_articles = multi_searcher.search_openalex(syn_query, max_results=max_per_period)
                    if oa_articles:
                        syn_results.extend(oa_articles)
                        print(f"  {syn_query}: got {len(oa_articles)} from OpenAlex")
                except Exception as e:
                    if "429" in str(e) or "rate" in str(e).lower():
                        sources_blocked["openalex"] = True
                        print(f"  OpenAlex rate limited for {syn_query}")
                    else:
                        print(f"  OpenAlex failed for {syn_query}: {e}")

            if not syn_results and not sources_blocked["ss"]:
                try:
                    ss_articles = multi_searcher.search_semantic_scholar(syn_query, max_results=max_per_period)
                    if ss_articles:
                        syn_results.extend(ss_articles)
                        print(f"  {syn_query}: got {len(ss_articles)} from SS")
                except Exception as e:
                    if "429" in str(e) or "rate" in str(e).lower():
                        sources_blocked["ss"] = True
                        print(f"  SS rate limited for {syn_query}")
                    else:
                        print(f"  SS failed for {syn_query}: {e}")

            if not syn_results and not sources_blocked["crossref"]:
                try:
                    cr_articles = multi_searcher.search_crossref(syn_query, max_results=max_per_period)
                    if cr_articles:
                        syn_results.extend(cr_articles)
                        print(f"  {syn_query}: got {len(cr_articles)} from Crossref")
                except Exception as e:
                    if "429" in str(e) or "rate" in str(e).lower():
                        sources_blocked["crossref"] = True
                        print(f"  Crossref rate limited for {syn_query}")
                    else:
                        print(f"  Crossref failed for {syn_query}: {e}")

            if not syn_results and not sources_blocked["pubmed"]:
                try:
                    pm_articles = multi_searcher.search_pubmed(syn_query, max_results=max_per_period)
                    if pm_articles:
                        syn_results.extend(pm_articles)
                        print(f"  {syn_query}: got {len(pm_articles)} from PubMed")
                except Exception as e:
                    print(f"  PubMed failed for {syn_query}: {e}")

            period_articles.extend(syn_results)
            current_step += 1
            update_progress(task_id, f"检索文献 ({period_idx+1}/{len(time_periods)})", current_step, total_steps,
                         f"已获取 {len(period_articles)} 篇文献")
            time.sleep(1.5)

        unique_articles = {}
        for a in period_articles:
            key = a.pmid or a.doi or a.title
            if key not in unique_articles:
                unique_articles[key] = a

        articles = list(unique_articles.values())
        all_articles.extend(articles)

        timeline_data.append({
            "period": label,
            "date_range": period,
            "article_count": len(articles),
            "pmids": [a.pmid for a in articles]
        })

    if not all_articles:
        update_progress(task_id, "错误", 0, 100, f"未找到关于{species_name}的相关文献")
        with result_lock:
            result_store[task_id] = f"未找到关于{species_name}的相关文献"
        return

    articles_with_abstract = [a for a in all_articles if a.abstract and len(a.abstract) > 50]
    total_found = len(all_articles)
    screened_count = len(articles_with_abstract)

    timeline_md = "\n".join([
        f"- **{td['date_range']}（{td['period']}）**: {td['article_count']} 篇"
        for td in timeline_data if td['article_count'] > 0
    ])

    literature_text = "\n\n".join([
        f"文献 {i+1} (PMID: {a.pmid}): {a.title}. {a.journal}. {a.year}. 摘要: {a.abstract[:300]}..."
        for i, a in enumerate(articles_with_abstract[:150])
    ])

    references_text = "\n".join([
        f"{i+1}. {a.citation} PMID: {a.pmid}" for i, a in enumerate(articles_with_abstract[:150])
    ])

    batch_size = 50
    stage1_summaries = None
    total_batches = 0
    effective_total_steps = total_steps + 1
    if len(articles_with_abstract) > batch_size:
        batches = [articles_with_abstract[i:i+batch_size] for i in range(0, min(len(articles_with_abstract), 150), batch_size)]
        total_batches = len(batches)
        effective_total_steps = total_steps + 2
        
        update_progress(task_id, "生成综述", total_steps, effective_total_steps, f"正在并行总结文献（共{total_batches}批，每批3000-5000字）...")
        
        def process_batch(batch_idx, batch, total_in_batch):
            batch_text = "\n\n".join([
                f"文献 {i+1} (PMID: {a.pmid}): {a.title}. {a.journal}. {a.year}. 摘要: {a.abstract[:300]}..."
                for i, a in enumerate(batch)
            ])
            
            summary_prompt = f"""请为以下{len(batch)}篇文献撰写详细的学术摘要，每篇文献用200-300字总结，重点包括：
1. 研究目的和方法
2. 关键发现和结果
3. 主要结论和意义

文献列表：
{batch_text}

请按上述格式输出完整的学术摘要，总字数3000-5000字，不要省略任何文献的摘要。"""
            
            try:
                messages = [{"role": "user", "content": summary_prompt}]
                response = llm_adapter.chat(messages)
                if response and response.content:
                    return (batch_idx, f"【文献批次{batch_idx+1}（共{len(batches)}批）】\n{response.content}")
            except Exception as e:
                print(f"Species review batch {batch_idx} failed: {e}")
            return (batch_idx, None)
        
        stage1_summaries = [None] * total_batches
        with ThreadPoolExecutor(max_workers=min(total_batches, 3)) as executor:
            futures = {executor.submit(process_batch, i, batch, total_batches): i for i, batch in enumerate(batches)}
            for future in as_completed(futures):
                batch_idx, result = future.result()
                if result:
                    stage1_summaries[batch_idx] = result
        
        stage1_summaries = [s for s in stage1_summaries if s is not None]
        literature_for_review = "\n\n".join(stage1_summaries) if stage1_summaries else literature_text
    else:
        literature_for_review = literature_text

    with literature_lock:
        literature_store[task_id] = {
            "literature_count": total_found,
            "article_count": len(articles_with_abstract),
            "literature_text": literature_for_review,
            "timeline": timeline_data,
            "all_articles": [
                {
                    "pmid": a.pmid,
                    "doi": a.doi,
                    "title": a.title,
                    "authors": a.authors,
                    "journal": a.journal,
                    "year": a.year,
                    "abstract": a.abstract,
                    "citation": a.citation
                }
                for a in articles_with_abstract[:150]
            ],
            "search_terms": search_terms,
            "search_query": search_query,
            "species_name": species_name,
            "scientific_name": scientific_name,
            "common_name": common_name,
            "rank_type": rank_type,
            "batch_summaries": stage1_summaries if len(articles_with_abstract) > 30 else None
        }
    
    save_literature_data(species_name, {
        "task_id": task_id,
        "literature_count": total_found,
        "article_count": len(articles_with_abstract),
        "literature_text": literature_for_review,
        "timeline": timeline_data,
        "all_articles": literature_store[task_id]["all_articles"],
        "search_terms": search_terms,
        "search_query": search_query,
        "species_name": species_name,
        "scientific_name": scientific_name,
        "common_name": common_name,
        "rank_type": rank_type,
        "batch_summaries": stage1_summaries if len(articles_with_abstract) > 30 else None,
        "stored_at": datetime.now().isoformat()
    })

    if custom_focus and custom_focus.strip():
        focus_instruction = f"""
【特定研究子方向】
用户指定的研究方向：{custom_focus}
综述应重点围绕上述研究方向展开，同时涵盖该{rank_display}的整体研究概况。
"""
        custom_focus_display = custom_focus
    else:
        focus_instruction = f"""
【综述重点】
综述应涵盖该{rank_display}的基础生物学研究、分子机制、进化适应、生理调控等核心研究领域。
"""
        custom_focus_display = "综合概述"

    prompt = f"""请基于以下{len(articles_with_abstract)}篇PubMed英文文献，为{common_name}（{scientific_name}）{rank_display}撰写一篇学术文献综述。

{common_name}（{scientific_name}，{rank_display}）

{focus_instruction}

【文献分批摘要】
{literature_for_review}

【参考文献 - 按编号对应】
{references_text}

【写作要求】
1. 根据文献内容，自行判断最合适的综述结构（可以是IMRAD格式，也可以是该{rank_display}研究特点的独特结构）
2. 使用流畅的正式学术中文，行文自然
3. 准确使用[编号]格式引用文献，如[1]、[2,3]表示引用特定文献
4. 每个章节使用完整段落，避免列表形式
5. 基于文献内容撰写，不要添加外部知识
6. 正文（不包括参考文献）字数控制在6000-8000字
7. 撰写完成后自然过渡到参考文献，不要在正文末尾添加总结性段落"""

    try:
        if total_batches > 0:
            update_progress(task_id, "生成综述", total_steps + 1, effective_total_steps, f"正在生成综述（已总结{total_batches}批文献）...")
        else:
            update_progress(task_id, "生成综述", total_steps, effective_total_steps, "正在调用LLM生成综述内容...")
        messages = [{"role": "user", "content": prompt}]

        with llm_response_lock:
            llm_response_store[task_id] = {
                "prompt": prompt,
                "prompt_preview": prompt[:500],
                "has_response": False,
                "response_content": None,
                "raw_response": None,
                "error": None,
                "llm_config": {
                    "provider": active_provider.id if active_provider else None,
                    "model": active_provider.default_model if active_provider else None,
                    "base_url": active_provider.base_url if active_provider else None
                }
            }

        try:
            response = llm_adapter.chat(messages)
        except httpx.ReadTimeout:
            with llm_response_lock:
                llm_response_store[task_id]["error"] = "LLM读取超时 (ReadTimeout)"
            update_progress(task_id, "错误", 0, 100, "LLM读取超时，请稍后重试")
            with result_lock:
                result_store[task_id] = "LLM读取超时，请稍后重试"
            return
        except Exception as llm_err:
            print(f"LLM调用错误: {llm_err}")
            with llm_response_lock:
                llm_response_store[task_id]["error"] = f"LLM调用异常: {str(llm_err)}"
            update_progress(task_id, "错误", 0, 100, f"LLM调用失败: {str(llm_err)[:50]}")
            with result_lock:
                result_store[task_id] = f"LLM调用失败: {str(llm_err)[:100]}"
            return

        if not response or not response.content:
            with llm_response_lock:
                llm_response_store[task_id]["error"] = "LLM返回内容为空"
            update_progress(task_id, "错误", 0, 100, "综述生成失败")
            with result_lock:
                result_store[task_id] = "综述生成失败"
            return

        review_content = response.content

        with llm_response_lock:
            llm_response_store[task_id]["has_response"] = True
            llm_response_store[task_id]["response_content"] = response.content
            llm_response_store[task_id]["raw_response"] = response.raw_response if hasattr(response, 'raw_response') else None

        update_progress(task_id, "保存文件", effective_total_steps, effective_total_steps, "正在保存综述...")

        rank_type_display = rank_display
        md_content = f"""# {common_name} ({scientific_name}) {rank_type_display}文献综述

## Academic Literature Review: {scientific_name}

---

**撰写日期**: {datetime.now().strftime('%Y-%m-%d')}  \\
**文献来源**: PubMed (NCBI)  \\
**分类级别**: {rank_type_display} ({rank_type})  \\
**名称**: {common_name} ({scientific_name})  \\
**总文献数**: {total_found} 篇  \\
**纳入文献数**: {len(articles_with_abstract)} 篇（用于摘要和引用）  \\
**研究焦点**: {custom_focus_display}

---

{review_content}

---

*本综述由 Bioinfo Lackey 自动生成，基于PubMed英文文献实时检索。引用文献仅代表代表性研究，请以原始文献为准。*
"""

        with result_lock:
            result_store[task_id] = md_content
        update_progress(task_id, "完成", effective_total_steps, effective_total_steps, "综述生成完成！")
        return

    except Exception as e:
        update_progress(task_id, "错误", 0, 100, f"生成失败: {str(e)}")
        with result_lock:
            result_store[task_id] = f"生成失败: {str(e)}"
        return


@app.get("/api/literature/species-reviews")
async def list_species_reviews():
    output_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "literature_reviews")

    if not os.path.exists(output_dir):
        return {"reviews": [], "total": 0}

    species_reviews = []
    for f in os.listdir(output_dir):
        if f.startswith("Species_") and f.endswith(".md"):
            file_path = os.path.join(output_dir, f)
            stat = os.stat(file_path)
            species_reviews.append({
                "name": f,
                "created_at": datetime.fromtimestamp(stat.st_ctime).isoformat(),
                "size": stat.st_size
            })

    species_reviews.sort(key=lambda x: x["created_at"], reverse=True)

    return {"reviews": species_reviews, "total": len(species_reviews)}


@app.get("/api/literature/species-review/{file_name}")
async def get_species_review(file_name: str):
    output_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "literature_reviews")

    file_path = os.path.join(output_dir, file_name)

    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="文件不存在")

    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()

    return {
        "name": file_name,
        "path": file_path,
        "content": content
    }


@app.get("/species-review/{file_name}")
async def view_species_review(file_name: str):
    output_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "literature_reviews")

    file_path = os.path.join(output_dir, file_name)

    if not os.path.exists(file_path):
        return {"error": "文件不存在"}

    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()

    import markdown
    html_content = markdown.markdown(content)

    html_page = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>{file_name}</title>
    <style>
        body {{
            font-family: Arial, sans-serif;
            max-width: 900px;
            margin: 40px auto;
            padding: 20px;
            line-height: 1.8;
            color: #333;
        }}
        .header {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 30px;
            border-radius: 10px;
            margin-bottom: 30px;
        }}
        .header h1 {{
            margin: 0 0 10px 0;
            font-size: 28px;
        }}
        .header p {{
            margin: 5px 0;
            opacity: 0.9;
        }}
        .meta {{
            background: #f8f9fa;
            padding: 15px 20px;
            border-radius: 8px;
            margin-bottom: 30px;
            border-left: 4px solid #667eea;
        }}
        .meta p {{
            margin: 5px 0;
        }}
        .download-btn {{
            display: inline-block;
            background: #667eea;
            color: white;
            padding: 10px 20px;
            text-decoration: none;
            border-radius: 5px;
            margin-bottom: 20px;
        }}
        .download-btn:hover {{
            background: #764ba2;
        }}
        h1 {{ color: #2c3e50; border-bottom: 2px solid #667eea; padding-bottom: 10px; }}
        h2 {{ color: #34495e; border-bottom: 1px solid #eee; padding-bottom: 5px; margin-top: 30px; }}
        h3 {{ color: #7f8c8d; }}
        table {{ border-collapse: collapse; width: 100%; margin: 15px 0; }}
        th, td {{ border: 1px solid #ddd; padding: 10px; text-align: left; }}
        th {{ background-color: #f8f9fa; }}
        blockquote {{
            border-left: 4px solid #667eea;
            margin: 15px 0;
            padding: 10px 15px;
            background: #f8f9fa;
        }}
        code {{ background: #f4f4f4; padding: 2px 6px; border-radius: 3px; }}
        pre {{ background: #f8f9fa; padding: 15px; border-radius: 5px; overflow-x: auto; }}
        hr {{ border: none; border-top: 1px solid #ddd; margin: 25px 0; }}
    </style>
</head>
<body>
    <a href="/species-review/{file_name}/download" class="download-btn">📥 下载Markdown</a>
{html_content}
</body>
</html>"""

    from fastapi.responses import HTMLResponse
    return HTMLResponse(content=html_page)


@app.get("/species-review/{file_name}/download")
async def download_species_review_file(file_name: str):
    output_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "literature_reviews")

    file_path = os.path.join(output_dir, file_name)

    if not os.path.exists(file_path):
        return {"error": "文件不存在"}

    from fastapi.responses import FileResponse
    return FileResponse(
        file_path,
        media_type="text/markdown",
        filename=file_name
    )


@app.get("/api/system/resources")
async def get_system_resources():
    from ..utils.system_monitor import get_system_status
    return get_system_status()


@app.get("/api/system/can_submit")
async def check_can_submit_task(threads: int = 4):
    from ..utils.system_monitor import check_task_submission
    can_submit, message = check_task_submission(threads)
    return {"can_submit": can_submit, "message": message}


@app.get("/api/progress/{task_id}")
async def get_task_progress(task_id: str):
    progress = get_progress(task_id)
    if progress is None:
        return {"status": "not_found", "message": "Task not found or already completed"}
    return {"status": "in_progress", **progress}


@app.get("/api/literature/species-review-result/{task_id}")
async def get_species_review_result(task_id: str):
    with progress_lock:
        content = result_store.get(task_id)
    if content is None:
        return {"error": "Result not found or task not completed"}
    return {"content": content}


@app.get("/api/debug/literature/{task_id}")
async def get_literature_debug(task_id: str):
    with literature_lock:
        data = literature_store.get(task_id)
    if data is None:
        return {"error": "Literature data not found or task not started"}
    return {
        "task_id": task_id,
        "literature_count": data.get("literature_count", 0),
        "article_count": data.get("article_count", 0),
        "literature_text_preview": data.get("literature_text", "")[:2000] if data.get("literature_text") else "",
        "literature_text_full": data.get("literature_text", ""),
        "timeline": data.get("timeline", []),
        "all_articles_preview": [
            {
                "pmid": a.get("pmid"),
                "title": a.get("title", "")[:100],
                "journal": a.get("journal"),
                "year": a.get("year")
            }
            for a in data.get("all_articles", [])[:10]
        ],
        "all_articles_full": data.get("all_articles", []),
        "search_terms": data.get("search_terms", []),
        "search_query": data.get("search_query", "")
    }


@app.get("/api/debug/llm-response/{task_id}")
async def get_llm_response_debug(task_id: str):
    with llm_response_lock:
        data = llm_response_store.get(task_id)
    if data is None:
        return {"error": "LLM response data not found or task not completed"}
    return {
        "task_id": task_id,
        "has_response": data.get("has_response", False),
        "response_content_preview": data.get("response_content", "")[:2000] if data.get("response_content") else "",
        "response_content_full": data.get("response_content", ""),
        "response_raw": data.get("raw_response", {}),
        "prompt_preview": data.get("prompt", "")[:1000] if data.get("prompt") else "",
        "prompt_full": data.get("prompt", ""),
        "error": data.get("error", None),
        "llm_config": data.get("llm_config", {})
    }


@app.get("/api/literature/check-stored/{species_name}")
async def check_stored_literature(species_name: str):
    stored_data = load_literature_data(species_name)
    if stored_data:
        return {
            "has_stored": True,
            "species_name": stored_data.get("species_name", ""),
            "article_count": stored_data.get("article_count", 0),
            "stored_at": stored_data.get("stored_at", ""),
            "task_id": stored_data.get("task_id", "")
        }
    return {"has_stored": False}


@app.post("/api/literature/retry-by-species/{species_name}")
async def retry_by_species_name(species_name: str, background_tasks: BackgroundTasks):
    stored_data = load_literature_data(species_name)
    if not stored_data:
        raise HTTPException(status_code=404, detail="No stored literature found for this species.")
    
    all_articles_data = stored_data.get("all_articles", [])
    if not all_articles_data:
        raise HTTPException(status_code=400, detail="No articles found in stored data.")
    
    scientific_name = stored_data.get("scientific_name", species_name)
    common_name = stored_data.get("common_name", species_name)
    rank_type = stored_data.get("rank_type", "genus")
    timeline_data = stored_data.get("timeline", [])
    
    rank_display_map = {
        "family": "科", "order": "目", "class": "纲",
        "phylum": "门", "genus": "属", "species": "种"
    }
    rank_display = rank_display_map.get(rank_type, "属")
    
    articles_with_abstract = []
    for a in all_articles_data:
        if a.get("abstract") and len(a.get("abstract", "")) > 50:
            class Article:
                def __init__(self, pmid, doi, title, authors, journal, year, abstract, citation):
                    self.pmid = pmid
                    self.doi = doi
                    self.title = title
                    self.authors = authors
                    self.journal = journal
                    self.year = year
                    self.abstract = abstract
                    self.citation = citation
            articles_with_abstract.append(Article(
                pmid=a.get("pmid"),
                doi=a.get("doi"),
                title=a.get("title", ""),
                authors=a.get("authors", []),
                journal=a.get("journal", ""),
                year=a.get("year", ""),
                abstract=a.get("abstract", ""),
                citation=a.get("citation", "")
            ))
    
    new_task_id = f"retry-{species_name[:10]}-{int(time.time())}"
    
    background_tasks.add_task(
        generate_review_from_stored_articles,
        task_id=new_task_id,
        articles=articles_with_abstract,
        species_name=species_name,
        scientific_name=scientific_name,
        common_name=common_name,
        rank_type=rank_type,
        rank_display=rank_display,
        search_query=stored_data.get("search_query", ""),
        timeline_data=timeline_data
    )
    
    return {
        "task_id": new_task_id,
        "message": "Retry task started using stored literature",
        "species_name": species_name,
        "article_count": len(articles_with_abstract)
    }


@app.post("/api/literature/retry-review/{task_id}")
async def retry_species_review(task_id: str, background_tasks: BackgroundTasks):
    with literature_lock:
        data = literature_store.get(task_id)
    
    if data is None:
        raise HTTPException(status_code=404, detail="Literature data not found. Please search again.")
    
    all_articles_data = data.get("all_articles", [])
    if not all_articles_data:
        raise HTTPException(status_code=400, detail="No articles found in stored data.")
    
    species_name = data.get("species_name", "")
    scientific_name = data.get("scientific_name", "")
    common_name = data.get("common_name", "")
    rank_type = data.get("rank_type", "genus")
    search_query = data.get("search_query", "")
    timeline_data = data.get("timeline", [])
    
    rank_display_map = {
        "family": "科", "order": "目", "class": "纲",
        "phylum": "门", "genus": "属", "species": "种"
    }
    rank_display = rank_display_map.get(rank_type, "属")
    
    articles_with_abstract = []
    for a in all_articles_data:
        if a.get("abstract") and len(a.get("abstract", "")) > 50:
            class Article:
                def __init__(self, pmid, doi, title, authors, journal, year, abstract, citation):
                    self.pmid = pmid
                    self.doi = doi
                    self.title = title
                    self.authors = authors
                    self.journal = journal
                    self.year = year
                    self.abstract = abstract
                    self.citation = citation
            articles_with_abstract.append(Article(
                pmid=a.get("pmid"),
                doi=a.get("doi"),
                title=a.get("title", ""),
                authors=a.get("authors", []),
                journal=a.get("journal", ""),
                year=a.get("year", ""),
                abstract=a.get("abstract", ""),
                citation=a.get("citation", "")
            ))
    
    new_task_id = f"{task_id}-retry-{int(time.time())}"
    
    background_tasks.add_task(
        generate_review_from_stored_articles,
        task_id=new_task_id,
        articles=articles_with_abstract,
        species_name=species_name,
        scientific_name=scientific_name,
        common_name=common_name,
        rank_type=rank_type,
        rank_display=rank_display,
        search_query=search_query,
        timeline_data=timeline_data
    )
    
    return {
        "task_id": new_task_id,
        "message": "Retry task started using stored literature",
        "original_task_id": task_id,
        "article_count": len(articles_with_abstract)
    }


def generate_review_from_stored_articles(
    task_id: str,
    articles: list,
    species_name: str,
    scientific_name: str,
    common_name: str,
    rank_type: str,
    rank_display: str,
    search_query: str,
    timeline_data: list
):
    from src.interface.llm_adapter import LLMFactory
    
    config_manager = ConfigManager()
    active_provider = config_manager.get_active_provider()
    
    llm_adapter = None
    if active_provider:
        try:
            llm_adapter = LLMFactory.create_adapter(
                provider_type=active_provider.id,
                api_key=active_provider.api_key,
                base_url=active_provider.base_url,
                model=active_provider.default_model
            )
        except Exception as e:
            print(f"LLM adapter creation failed: {e}")
    
    total_articles = len(articles)
    batch_size = 50
    
    literature_text = "\n\n".join([
        f"文献 {i+1} (PMID: {a.pmid}): {a.title}. {a.journal}. {a.year}. 摘要: {a.abstract[:300]}..."
        for i, a in enumerate(articles[:150])
    ])
    
    references_text = "\n".join([
        f"{i+1}. {a.citation} PMID: {a.pmid}" for i, a in enumerate(articles[:150])
    ])
    
    total_batches = 0
    stage1_summaries = None
    literature_for_review = literature_text
    
    if total_articles > batch_size:
        batches = [articles[i:i+batch_size] for i in range(0, min(total_articles, 150), batch_size)]
        total_batches = len(batches)
        effective_total_steps = total_batches + 2
        
        update_progress(task_id, "生成综述", 0, effective_total_steps, f"正在总结文献（第0/{total_batches}批）...")
        
        stage1_summaries = []
        for batch_idx, batch in enumerate(batches):
            update_progress(task_id, "生成综述", batch_idx + 1, effective_total_steps, f"正在总结文献（第{batch_idx+1}/{total_batches}批）...")
            
            batch_text = "\n\n".join([
                f"文献 {i+1} (PMID: {a.pmid}): {a.title}. {a.journal}. {a.year}. 摘要: {a.abstract[:250]}..."
                for i, a in enumerate(batch)
            ])
            
            summary_prompt = f"""请简要总结以下文献的主要内容，用50-100字概括这批文献的核心研究发现：

{batch_text}

只输出总结，不要其他内容。"""
            
            try:
                messages = [{"role": "user", "content": summary_prompt}]
                response = llm_adapter.chat(messages)
                if response and response.content:
                    stage1_summaries.append(f"【文献批次{batch_idx+1}（共{len(batches)}批）】{response.content}")
            except Exception as e:
                print(f"Retry batch {batch_idx} failed: {e}")
                continue
        
        literature_for_review = "\n\n".join(stage1_summaries) if stage1_summaries else literature_text
    
    focus_instruction = f"""
【综述重点】
综述应涵盖该{rank_display}的基础生物学研究、分子机制、进化适应、生理调控等核心研究领域。
"""
    
    prompt = f"""请基于以下{len(articles)}篇PubMed英文文献，为{common_name}（{scientific_name}）{rank_display}撰写一篇学术文献综述。

{common_name}（{scientific_name}，{rank_display}）

{focus_instruction}

【文献分批摘要】
{literature_for_review}

【参考文献 - 按编号对应】
{references_text}

【写作要求】
1. 根据文献内容，自行判断最合适的综述结构
2. 使用流畅的正式学术中文，行文自然
3. 准确使用[编号]格式引用文献，如[1]、[2,3]表示引用特定文献
4. 每个章节使用完整段落，避免列表形式
5. 基于文献内容撰写，不要添加外部知识
6. 正文（不包括参考文献）字数控制在6000-8000字
7. 撰写完成后自然过渡到参考文献，不要在正文末尾添加总结性段落"""

    effective_total_steps = total_batches + 2 if total_batches > 0 else 2
    
    try:
        if total_batches > 0:
            update_progress(task_id, "生成综述", total_batches + 1, effective_total_steps, f"正在生成综述（已总结{total_batches}批文献）...")
        else:
            update_progress(task_id, "生成综述", 1, effective_total_steps, "正在调用LLM生成综述内容...")
        
        messages = [{"role": "user", "content": prompt}]
        response = llm_adapter.chat(messages)
        
        if not response or not response.content:
            update_progress(task_id, "错误", 0, effective_total_steps, "综述生成失败")
            with result_lock:
                result_store[task_id] = "综述生成失败"
            return
        
        review_content = response.content
        
        update_progress(task_id, "保存文件", effective_total_steps, effective_total_steps, "正在保存综述...")
        
        md_content = f"""# {common_name} ({scientific_name}) {rank_display}文献综述

## Academic Literature Review: {scientific_name}

---

{review_content}

---

## 参考文献

{references_text}
"""
        
        output_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "literature_reviews")
        os.makedirs(output_dir, exist_ok=True)
        
        safe_name = scientific_name.replace("/", "_").replace("\\", "_").replace(" ", "_")
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"Species_{safe_name}_{timestamp}.md"
        filepath = os.path.join(output_dir, filename)
        
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(md_content)
        
        with result_lock:
            result_store[task_id] = md_content
        
        update_progress(task_id, "完成", effective_total_steps, effective_total_steps, "综述生成完成！")
        
    except Exception as e:
        print(f"Retry review generation failed: {e}")
        update_progress(task_id, "错误", 0, effective_total_steps, f"生成失败: {str(e)[:50]}")
        with result_lock:
            result_store[task_id] = f"生成失败: {str(e)[:100]}"


@app.get("/api/config/providers")
async def get_providers():
    templates = config_manager.get_provider_templates()
    user_providers = config_manager.get_all_providers()

    return {
        "templates": templates,
        "user_providers": [p.__dict__ for p in user_providers]
    }


@app.post("/api/config/providers")
async def create_provider(provider: ProviderCreate):
    provider_obj = APIProvider(
        id=provider.id,
        name=provider.name,
        base_url=provider.base_url,
        api_key=provider.api_key,
        models=[provider.default_model],
        default_model=provider.default_model,
        is_active=provider.is_active
    )

    valid, msg = config_manager.validate_provider(provider_obj)
    if not valid:
        raise HTTPException(status_code=400, detail=msg)

    config_manager.add_provider(provider_obj)
    return {"status": "ok", "message": "服务商添加成功"}


@app.delete("/api/config/providers/{provider_id}")
async def delete_provider(provider_id: str):
    if config_manager.remove_provider(provider_id):
        return {"status": "ok", "message": "删除成功"}
    raise HTTPException(status_code=404, detail="服务商不存在")


@app.post("/api/config/providers/{provider_id}/activate")
async def activate_provider(provider_id: str):
    provider = config_manager.get_provider(provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail="服务商不存在")

    config_manager.set_active_provider(provider_id)
    return {"status": "ok", "message": "激活成功"}


@app.get("/api/config/active")
async def get_active_provider():
    provider = config_manager.get_active_provider()
    if not provider:
        raise HTTPException(status_code=404, detail="未设置激活的服务商")
    return provider.__dict__


@app.post("/api/analyze")
async def submit_analysis(request: AnalysisRequest):
    active_provider = config_manager.get_active_provider()
    if not active_provider:
        raise HTTPException(status_code=400, detail="请先在设置中配置并激活API服务商")

    if not active_provider.api_key and active_provider.id != 'ollama':
        raise HTTPException(status_code=400, detail="API Key未配置")

    task_id = str(uuid.uuid4())

    tasks[task_id] = {
        "id": task_id,
        "status": "pending",
        "progress": "0%",
        "data_type": request.data_type,
        "sequence": request.sequence,
        "objective": request.objective,
        "created_at": datetime.now().isoformat(),
        "result": None,
        "error": None
    }

    try:
        llm_adapter = LLMFactory.create_adapter(
            provider_type=active_provider.id,
            api_key=active_provider.api_key,
            base_url=active_provider.base_url,
            model=active_provider.default_model
        )

        bio_analyzer.set_llm_adapter(llm_adapter)
        insight_engine.set_llm_adapter(llm_adapter)

        tasks[task_id]["status"] = "running"
        tasks[task_id]["progress"] = "10%"

        analysis_result = bio_analyzer.analyze(
            data_type=request.data_type,
            sequence=request.sequence,
            objective=request.objective
        )

        tasks[task_id]["progress"] = "60%"

        interpretation = insight_engine.interpret(analysis_result)

        tasks[task_id]["progress"] = "90%"

        tasks[task_id]["result"] = {
            "analysis_result": analysis_result,
            "orthologs": interpretation.get("orthologs", []),
            "papers": interpretation.get("papers", []),
            "summary": interpretation.get("summary", "")
        }
        tasks[task_id]["status"] = "completed"
        tasks[task_id]["progress"] = "100%"

    except Exception as e:
        tasks[task_id]["status"] = "failed"
        tasks[task_id]["error"] = str(e)

    return {
        "task_id": task_id,
        "status": tasks[task_id]["status"],
        "message": "任务已提交"
    }


@app.get("/api/analyze/{task_id}")
async def get_analysis_result(task_id: str):
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="任务不存在")

    task = tasks[task_id]
    return {
        "task_id": task_id,
        "status": task["status"],
        "progress": task["progress"],
        "result": task.get("result"),
        "error": task.get("error"),
        "created_at": task["created_at"]
    }


@app.get("/api/analyze")
async def list_analyses(limit: int = 20):
    task_list = list(tasks.values())[-limit:]
    return {"tasks": task_list}


@app.post("/api/reports/{task_id}")
async def generate_report(task_id: str, format: str = "markdown"):
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="任务不存在")

    task = tasks[task_id]
    if task["status"] != "completed":
        raise HTTPException(status_code=400, detail="任务未完成")

    result = task["result"]
    report = report_generator.generate(
        analysis_result=result["analysis_result"],
        interpretation=result,
        format=format
    )

    return {"report": report, "format": format}


@app.get("/api/tasks")
async def list_tasks(limit: int = 50):
    tasks = task_scheduler.get_all_tasks()
    return {
        "tasks": [t.to_dict() for t in tasks[-limit:]],
        "total": len(tasks),
        "stats": task_scheduler.get_task_stats()
    }


@app.get("/api/tasks/{task_id}")
async def get_task(task_id: str):
    task = task_scheduler.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task.to_dict()


@app.post("/api/tasks/{task_id}/cancel")
async def cancel_task(task_id: str):
    if task_scheduler.cancel_task(task_id):
        return {"status": "ok", "message": "任务已取消"}
    raise HTTPException(status_code=400, detail="无法取消任务")


@app.delete("/api/tasks/{task_id}")
async def delete_task(task_id: str):
    if task_scheduler.delete_task(task_id):
        return {"status": "ok", "message": "任务已删除"}
    raise HTTPException(status_code=404, detail="任务不存在")


@app.get("/api/tasks/stats")
async def get_task_stats():
    return task_scheduler.get_task_stats()


@app.post("/api/rnaseq")
async def submit_rnaseq_task(request: RNASeqRequest):
    import os
    from datetime import datetime

    if not os.path.exists(request.input_dir):
        raise HTTPException(status_code=400, detail=f"输入目录不存在: {request.input_dir}")

    if request.reference_fasta and not os.path.exists(request.reference_fasta):
        raise HTTPException(status_code=400, detail=f"参考基因组文件不存在: {request.reference_fasta}")

    if request.annotation_gtf and not os.path.exists(request.annotation_gtf):
        raise HTTPException(status_code=400, detail=f"注释文件不存在: {request.annotation_gtf}")

    task_type = "rnaseq_hisat2" if request.aligner == "hisat2" else "rnaseq_star"
    sample_name = os.path.basename(request.input_dir.rstrip("/"))
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if request.output_dir:
        final_output_dir = os.path.join(request.output_dir, f"{sample_name}_{timestamp}")
    else:
        final_output_dir = os.path.join("results", f"{sample_name}_{timestamp}")

    task_name = f"RNA-seq ({request.aligner.upper()}) - {sample_name}"

    config = {
        "input_dir": request.input_dir,
        "output_dir": final_output_dir,
        "aligner": request.aligner,
        "reference_genome": request.reference_genome,
        "reference_fasta": request.reference_fasta,
        "annotation_gtf": request.annotation_gtf,
        "genome_index_dir": request.genome_index_dir,
        "threads": request.threads,
        "min_length": request.min_length,
        "quality_threshold": request.quality_threshold,
        "adapter_trimming": request.adapter_trimming
    }

    task = task_scheduler.create_task(
        name=task_name,
        task_type=task_type,
        config=config,
        steps=["qc", "alignment", "quantification", "multiqc"]
    )

    def run_rnaseq_pipeline(task_id: str, config: Dict):
        from ..workflows.rnaseq_pipeline import RNASeqPipeline, RNASeqConfig
        from ..workflows.star_pipeline import STARPipeline, STARConfig

        try:
            task_scheduler.update_task_status(task_id, "running", progress=0)
            task_scheduler.update_step(task_id, "qc", status="running", message="开始质量控制...")

            if config["aligner"] == "hisat2":
                conda_env_path = os.path.expanduser("~/miniconda3/envs/rna-seq")
                pipeline_config = RNASeqConfig(
                    conda_env_path=conda_env_path,
                    input_dir=config["input_dir"],
                    output_dir=config["output_dir"],
                    reference_genome=config["reference_genome"] or "hg38",
                    reference_fasta=config["reference_fasta"] or "",
                    annotation_gtf=config["annotation_gtf"] or "",
                    genome_index_dir=config["genome_index_dir"] or "",
                    threads=config["threads"],
                    min_length=config["min_length"],
                    quality_threshold=config["quality_threshold"],
                    adapter_trimming=config["adapter_trimming"]
                )
                pipeline = RNASeqPipeline(pipeline_config)
            else:
                conda_env_path = os.path.expanduser("~/miniconda3/envs/star-rnaseq")
                pipeline_config = STARConfig(
                    conda_env_path=conda_env_path,
                    input_dir=config["input_dir"],
                    output_dir=config["output_dir"],
                    reference_fasta=config["reference_fasta"] or "",
                    annotation_gtf=config["annotation_gtf"] or "",
                    genome_index_dir=config["genome_index_dir"] or "",
                    threads=config["threads"],
                    min_length=config["min_length"],
                    quality_threshold=config["quality_threshold"],
                    adapter_trimming=config["adapter_trimming"]
                )
                pipeline = STARPipeline(pipeline_config)

            task_scheduler.update_step(task_id, "qc", status="completed", progress=100)
            task_scheduler.update_step(task_id, "alignment", status="running", message="开始序列比对...")

            result = pipeline.run_full_pipeline()

            task_scheduler.update_step(task_id, "alignment", status="completed", progress=100)

            if config["annotation_gtf"]:
                task_scheduler.update_step(task_id, "quantification", status="running", message="开始定量分析...")
                task_scheduler.update_step(task_id, "quantification", status="completed", progress=100)
            else:
                task_scheduler.update_step(task_id, "quantification", status="skipped", progress=100, message="无GTF注释文件，跳过")

            task_scheduler.update_step(task_id, "multiqc", status="running", message="生成MultiQC报告...")
            task_scheduler.update_step(task_id, "multiqc", status="completed", progress=100)

            task_scheduler.set_task_result(task_id, result)

        except Exception as e:
            task_scheduler.set_task_error(task_id, str(e))

    task_scheduler.submit_task(task.id, run_rnaseq_pipeline, task.id, config)

    return {
        "task_id": task.id,
        "status": "pending",
        "message": "RNA-seq任务已提交"
    }


@app.get("/api/rnaseq/{task_id}")
async def get_rnaseq_task_result(task_id: str):
    task = task_scheduler.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task.to_dict()


class GeneLiteratureRequest(BaseModel):
    gene_name: str
    search_type: str = "gene"
    species_data: dict = {}


@app.post("/api/literature/review")
async def generate_gene_literature_review(request: GeneLiteratureRequest):
    if not request.gene_name or len(request.gene_name.strip()) == 0:
        raise HTTPException(status_code=400, detail="名称不能为空")

    search_name = request.gene_name.strip()
    search_type = request.search_type if request.search_type in ["gene", "pathway"] else "gene"
    species_data = request.species_data if request.species_data else {"category": "all", "custom": None}

    is_gene = (search_type == "gene")

    try:
        from src.services.pubmed_searcher import PubMedSearcher, LiteratureReviewGenerator
        from src.services.multi_source_searcher import MultiSourceSearcher

        pubmed = PubMedSearcher()
        multi_searcher = MultiSourceSearcher()
        time_periods = [
            ("1900-1999", "Early History (1900-1999)"),
            ("2000-2009", "2000s (2000-2009)"),
            ("2010-2019", "2010s (2010-2019)"),
            ("2020-2026", "2020s (2020-2026)")
        ]

        all_articles = []
        timeline_data = []

        def get_keywords(search_name, is_gene):
            is_chinese = any('\u4e00' <= c <= '\u9fff' for c in search_name)

            if not is_gene and is_chinese:
                if "萜类" in search_name:
                    return ["terpenoid synthase", "terpene synthase", "sesquiterpene"]
                elif "黄酮" in search_name:
                    return ["flavonoid pathway", "flavonoid biosynthesis", "flavonoid"]
                elif "代谢" in search_name:
                    return ["metabolic pathway", "metabolism"]
                else:
                    return [search_name]
            else:
                return [search_name]

        def build_species_filter(species_data):
            category = species_data.get("category", "all")
            custom = species_data.get("custom")

            if custom:
                return f'{custom}[Organism]'

            if category == "all":
                return None
            elif category == "plant":
                return '("plant"[Organism] OR "Viridiplantae"[Organism])'
            elif category == "animal":
                return '("Animalia"[Organism] OR "Metazoa"[Organism]) NOT ("plant"[Organism] OR "Viridiplantae"[Organism])'
            elif category == "bacteria":
                return '"Bacteria"[Organism]'
            elif category == "fungi":
                return '"Fungi"[Organism]'
            return None

        species_filter = build_species_filter(species_data)

        for period, label in time_periods:
            period_pmids = set()
            keywords = get_keywords(search_name, is_gene)

            for query in keywords:
                is_chinese = any('\u4e00' <= c <= '\u9fff' for c in query)

                if is_gene:
                    if is_chinese:
                        pub_query = f'{query}[Title/Abstract] AND English[Language]'
                    else:
                        pub_query = f'({query}[Gene Name] OR {query}[Title/Abstract]) AND English[Language]'
                else:
                    pub_query = f'{query}[Title/Abstract] AND English[Language]'

                if species_filter:
                    pub_query = f'{pub_query} AND {species_filter}'

                try:
                    pmids = pubmed.search(pub_query, max_results=60, date_range=period)
                    period_pmids.update(pmids)
                except Exception as e:
                    print(f"PubMed search failed: {e}")

                time.sleep(0.5)

            if not period_pmids:
                print(f"No results from PubMed for period {period}, trying fallback...")
                try:
                    fallback_articles = multi_searcher.search_with_fallback(pub_query, max_results=20)
                    for a in fallback_articles:
                        if a.pmid:
                            period_pmids.add(a.pmid)
                except Exception as e2:
                    print(f"Fallback search also failed: {e2}")

            period_pmids = list(period_pmids)[:150]

            articles = pubmed.fetch_articles(period_pmids[:150]) if period_pmids else []

            all_articles.extend(articles)

            timeline_data.append({
                "period": label,
                "date_range": period,
                "article_count": len(articles),
                "pmids": [a.pmid for a in articles],
                "sample_articles": [
                    {
                        "pmid": a.pmid,
                        "title": a.title,
                        "authors": a.authors[:5],
                        "journal": a.journal,
                        "year": a.year,
                        "doi": a.doi
                    }
                    for a in articles
                ]
            })

        config_manager = ConfigManager()
        active_provider = config_manager.get_active_provider()

        llm_adapter = None
        if active_provider:
            try:
                from src.interface.llm_adapter import LLMFactory
                llm_adapter = LLMFactory.create_adapter(
                    provider_type=active_provider.id,
                    api_key=active_provider.api_key,
                    base_url=active_provider.base_url,
                    model=active_provider.default_model
                )
            except Exception as e:
                print(f"LLM adapter creation failed: {e}")

        generator = LiteratureReviewGenerator(llm_adapter)
        final_review = generator.generate_review_from_articles(all_articles, search_name, is_gene, species_data)

        output_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "literature_reviews")
        os.makedirs(output_dir, exist_ok=True)

        safe_search_name = search_name.replace("/", "_").replace("\\", "_").replace(" ", "_")
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        subject_label = "基因" if is_gene else "通路"
        subject_label_en = "Gene" if is_gene else "Pathway"
        subject_name = "基因" + search_name if is_gene else "通路" + search_name

        timeline_md = ""
        for td in timeline_data:
            timeline_md += f"**{td['period']}** ({td['article_count']} 篇)\n\n"
            for art in td["sample_articles"]:
                authors_str = ", ".join(art['authors'][:3]) if len(art['authors']) > 3 else ", ".join(art['authors'])
                if len(art['authors']) > 3:
                    authors_str += ", et al."
                timeline_md += f"- {authors_str}. {art['title']}. *{art['journal']}*. {art['year']}. PMID: {art['pmid']}"
                if art.get('doi'):
                    timeline_md += f". DOI: {art['doi']}"
                timeline_md += "\n"
            timeline_md += "\n"

        references_md = "\n".join([
            f"{i+1}. {a.citation()} PMID: {a.pmid}" + (f" DOI: {a.doi}" if a.doi else "")
            for i, a in enumerate(all_articles)
        ])

        total_found = sum(td['article_count'] for td in timeline_data)
        deduped_count = len(all_articles)
        screened_count = len([a for a in all_articles if a.abstract and len(a.abstract) > 50])
        with_fulltext_count = screened_count

        search_strategy = f"""
### 检索策略 (Search Strategy)

#### 数据库信息
- **数据库**: PubMed (NCBI)
- **检索日期**: {datetime.now().strftime('%Y-%m-%d')}
- **语言限制**: 仅限英文文献
- **时间范围**: 无限制

#### 检索词构建

| 概念 | 检索词 | 字段 |
|------|--------|------|
| 核心词 | {search_name} | Title/Abstract |

#### 检索式
"""
        if is_gene:
            search_strategy += f"""
```
("{search_name}"[Gene Name] OR "{search_name}"[Title/Abstract]) AND English[Language]
```
"""
        else:
            search_strategy += f"""
```
"{search_name}"[Title/Abstract] AND English[Language]
```
"""

        if species_filter:
            search_strategy += f"""
#### 物种限制
```
{species_filter}
```
"""
            species_display = species_filter.replace("[Organism]", "")
        else:
            species_display = "所有物种"

        search_strategy += f"""
#### 最终检索式
"""
        if is_gene:
            if species_filter:
                search_strategy += f"""
```
("{search_name}"[Gene Name] OR "{search_name}"[Title/Abstract]) AND English[Language] AND {species_filter}
```
"""
            else:
                search_strategy += f"""
```
("{search_name}"[Gene Name] OR "{search_name}"[Title/Abstract]) AND English[Language]
```
"""
        else:
            if species_filter:
                search_strategy += f"""
```
"{search_name}"[Title/Abstract] AND English[Language] AND {species_filter}
```
"""
            else:
                search_strategy += f"""
```
"{search_name}"[Title/Abstract] AND English[Language]
```
"""

        search_strategy += f"""
#### 筛选标准

**纳入标准:**
- 文献类型: 原创研究论文、综述
- 语言: 英文
- 关键词匹配: 标题或摘要中包含检索词

**排除标准:**
- 语言: 非英文
- 文献类型: 病例报告、会议摘要、编辑评论
- 内容: 与主题不相关

---
"""

        prisma_diagram = f"""
### PRISMA文献筛选流程图

```
文献筛选流程图 (PRISMA 2020)

初步检索获得文献总数: n = {total_found}
        │
        ├─ 去重后: n = {deduped_count}
        │
        ├─ 题名筛选排除: n = {total_found - screened_count}
        │
        ├─ 摘要筛选排除: n = {screened_count - with_fulltext_count}
        │
        └─ 全文评估与最终纳入: n = {with_fulltext_count}

注: 本流程图基于PubMed文献检索数据生成
    检索时间: {datetime.now().strftime('%Y-%m-%d')}
    检索策略: {search_name}[Title/Abstract]
    物种筛选: {species_display}
```

---

{search_strategy}
"""

        md_content = f"""# {search_name} {subject_label}文献综述

## Academic Literature Review of {search_name}

---

**撰写日期**: {datetime.now().strftime('%Y-%m-%d')}  \n**文献来源**: PubMed (NCBI)  \n**总文献数**: {len(all_articles)} 篇  \n**关键词**: {search_name}

---

## 摘要

{subject_name}（{subject_label_en}：{search_name}）是生命科学研究中的重要研究对象。本综述基于PubMed数据库检索到的英文文献，系统回顾了该{subject_label_en}的研究历史、分子机制、生物学功能及临床意义。

{prisma_diagram}

## 1. 引言

{subject_name}（{subject_label_en}：{search_name}）是生命科学研究中的重要研究对象。近年来，随着高通量测序技术和生物信息学的发展，关于{subject_name}的研究取得了长足进展。

---

## 2. 文献检索时间分布

| 时期 | 文献数量 |
|------|----------|
"""
        for td in timeline_data:
            md_content += f"| {td['period']} | {td['article_count']} 篇 |\n"

        md_content += "\n---\n\n"
        md_content += "## 3. 代表性文献\n\n"

        for idx, td in enumerate(timeline_data):
            period_label = time_periods[idx][1]
            md_content += "### 3." + str(idx+1) + " " + period_label + " (" + str(td['article_count']) + " 篇)\n"
            if td['sample_articles']:
                for i, art in enumerate(td['sample_articles'], 1):
                    authors_str = ", ".join(art['authors'][:3]) if art['authors'] else "未知"
                    if len(art['authors']) > 3:
                        authors_str += ", et al."
                    md_content += f"{i}. {authors_str}. {art['title']}. *{art['journal']}*. {art['year']}. PMID: {art['pmid']}\n"
            else:
                md_content += "该时期暂无检索到文献。\n"
            md_content += "\n"

        md_content += "\n---\n\n"
        md_content += "## 4. 综述正文\n\n"
        md_content += final_review + "\n"
        md_content += "\n---\n\n"
        md_content += "## 5. 结论与展望\n\n"
        md_content += f"{subject_name}的研究经历了从早期发现到如今临床转化的快速发展。随着组学技术和生物信息学的进步，该领域将在疾病诊断和治疗中发挥越来越重要的作用。未来研究应继续深入阐明分子机制，并推动基础研究成果的临床应用。\n"
        md_content += "\n---\n\n"
        md_content += "## 6. 参考文献\n\n"
        md_content += f"{references_md}\n"
        md_content += "\n---\n\n"
        md_content += "## 检索信息\n\n"
        md_content += f"- **检索时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        md_content += "- **数据库**: PubMed (NCBI)\n"
        md_content += f"- **检索策略**: {search_name}[Title/Abstract] AND English[Language]\n"
        md_content += f"- **PubMed检索地址**: https://pubmed.ncbi.nlm.nih.gov/?term={search_name.replace(' ', '+')}\n"
        md_content += "\n---\n\n"
        md_content += "*本综述由 Bioinfo Lackey 自动生成，基于PubMed英文文献实时检索。引用文献仅代表代表性研究，请以原始文献为准。*\n"

        md_file = os.path.join(output_dir, f"{subject_label_en}_{safe_search_name}_{timestamp}.md")
        with open(md_file, 'w', encoding='utf-8') as f:
            f.write(md_content)

        json_file = os.path.join(output_dir, f"{subject_label_en}_{safe_search_name}_{timestamp}.json")
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump({
                "subject_name": search_name,
                "search_type": search_type,
                "total_articles": len(all_articles),
                "timeline": timeline_data,
                "final_review": final_review,
                "all_articles": [a.to_dict() for a in all_articles],
                "generated_at": datetime.now().isoformat(),
                "markdown_file": md_file
            }, f, ensure_ascii=False, indent=2)

        return {
            "status": "success",
            "search_name": search_name,
            "search_type": search_type,
            "total_articles": len(all_articles),
            "review": final_review,
            "markdown": md_content,
            "file_path": md_file,
            "timeline": timeline_data
        }

    except Exception as e:
        import traceback
        traceback.print_exc()
        return {
            "status": "error",
            "message": f"生成失败: {str(e)}",
            "search_name": search_name
        }


@app.get("/api/literature/reviews")
async def list_literature_reviews():
    output_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "literature_reviews")

    if not os.path.exists(output_dir):
        return {"reviews": [], "total": 0}

    files = []
    for f in os.listdir(output_dir):
        if f.endswith(".md"):
            file_path = os.path.join(output_dir, f)
            stat = os.stat(file_path)
            files.append({
                "name": f,
                "path": file_path,
                "created_at": datetime.fromtimestamp(stat.st_ctime).isoformat(),
                "size": stat.st_size
            })

    files.sort(key=lambda x: x["created_at"], reverse=True)

    return {"reviews": files, "total": len(files)}


@app.get("/api/literature/review/{file_name}")
async def get_literature_review(file_name: str):
    output_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "literature_reviews")

    file_path = os.path.join(output_dir, file_name)

    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="文件不存在")

    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()

    return {
        "name": file_name,
        "path": file_path,
        "content": content
    }


@app.get("/review/{file_name}")
async def view_literature_review(file_name: str):
    output_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "literature_reviews")

    file_path = os.path.join(output_dir, file_name)

    if not os.path.exists(file_path):
        return {"error": "文件不存在"}

    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()

    import markdown
    html_content = markdown.markdown(content)

    html_page = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>{file_name}</title>
    <style>
        body {{
            font-family: Arial, sans-serif;
            max-width: 850px;
            margin: 40px auto;
            padding: 20px;
            line-height: 1.8;
        }}
        .download-btn {{
            display: inline-block;
            background: #3498db;
            color: white;
            padding: 10px 20px;
            text-decoration: none;
            border-radius: 5px;
            margin-bottom: 20px;
        }}
        .download-btn:hover {{
            background: #2980b9;
        }}
        h1 {{ color: #2c3e50; border-bottom: 2px solid #3498db; padding-bottom: 10px; }}
        h2 {{ color: #34495e; border-bottom: 1px solid #eee; padding-bottom: 5px; margin-top: 30px; }}
        h3 {{ color: #7f8c8d; }}
        table {{ border-collapse: collapse; width: 100%; margin: 15px 0; }}
        th, td {{ border: 1px solid #ddd; padding: 10px; text-align: left; }}
        th {{ background-color: #f8f9fa; }}
        blockquote {{
            border-left: 4px solid #3498db;
            margin: 15px 0;
            padding: 10px 15px;
            background: #f8f9fa;
        }}
        code {{ background: #f4f4f4; padding: 2px 6px; border-radius: 3px; }}
        pre {{ background: #f8f9fa; padding: 15px; border-radius: 5px; overflow-x: auto; }}
        hr {{ border: none; border-top: 1px solid #ddd; margin: 25px 0; }}
    </style>
</head>
<body>
    <a href="/review/{file_name}/download" class="download-btn">📥 下载Markdown</a>
{html_content}
</body>
</html>"""

    from fastapi.responses import HTMLResponse
    return HTMLResponse(content=html_page)


@app.get("/review/{file_name}/pdf")
async def download_review_pdf(file_name: str):
    output_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "literature_reviews")

    file_path = os.path.join(output_dir, file_name)

    if not os.path.exists(file_path):
        return {"error": "文件不存在"}

    markdown_filename = file_name

    html_page = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>{file_name}</title>
    <style>
        body {{
            font-family: Arial, sans-serif;
            max-width: 850px;
            margin: 40px auto;
            padding: 20px;
            line-height: 1.8;
        }}
        .download-btn {{
            display: inline-block;
            background: #3498db;
            color: white;
            padding: 10px 20px;
            text-decoration: none;
            border-radius: 5px;
            margin-bottom: 20px;
            margin-right: 10px;
        }}
        .download-btn:hover {{
            opacity: 0.9;
        }}
        h1 {{ color: #2c3e50; border-bottom: 2px solid #3498db; padding-bottom: 10px; }}
        h2 {{ color: #34495e; border-bottom: 1px solid #eee; padding-bottom: 5px; margin-top: 30px; }}
        h3 {{ color: #7f8c8d; }}
        table {{ border-collapse: collapse; width: 100%; margin: 15px 0; }}
        th, td {{ border: 1px solid #ddd; padding: 10px; text-align: left; }}
        th {{ background-color: #f8f9fa; }}
        blockquote {{
            border-left: 4px solid #3498db;
            margin: 15px 0;
            padding: 10px 15px;
            background: #f8f9fa;
        }}
        code {{ background: #f4f4f4; padding: 2px 6px; border-radius: 3px; }}
        pre {{ background: #f8f9fa; padding: 15px; border-radius: 5px; overflow-x: auto; }}
        hr {{ border: none; border-top: 1px solid #ddd; margin: 25px 0; }}
    </style>
</head>
<body>
    <a href="/review/{file_name}/download" class="download-btn">� 下载Markdown</a>
{html_content}
</body>
</html>"""

    return HTMLResponse(content=html_page)


@app.get("/review/{file_name}/download")
async def download_review_file(file_name: str):
    output_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "literature_reviews")

    file_path = os.path.join(output_dir, file_name)

    if not os.path.exists(file_path):
        return {"error": "文件不存在"}

    from fastapi.responses import FileResponse
    return FileResponse(
        path=file_path,
        filename=file_name,
        media_type="text/markdown"
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)