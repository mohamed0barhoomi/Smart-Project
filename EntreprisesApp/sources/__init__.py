"""Connecteurs vers les sources de données. Pour en ajouter un : une sous-classe de Connecteur, puis une ligne ici."""
from .data_gov_tn import DataGovTn
from .fichier import FichierCsv
from .gleif import Gleif
from .opencorporates import OpenCorporates
from .ror import Ror
from .startup_tunisia import StartupTunisia
from .wikidata import Wikidata

CONNECTEURS = {c.code: c for c in (Wikidata, Gleif, Ror, StartupTunisia, DataGovTn, OpenCorporates, FichierCsv)}
