from os import getenv
from os.path import isdir, join
from glob import glob
from pathlib import Path

# exec-loaded helpers use the loader's absolute directory; direct imports use their own file
_stage_source_directory = Path(_eval_directory) if "_eval_directory" in globals() else Path(__file__).resolve().parent
_repository_directory = _stage_source_directory.resolve().parents[1]

try:
    EXPERIMENT
except NameError:
    EXPERIMENT = None

def get_repository_directory():
    """Return the checkout containing these evaluation helpers."""
    return _repository_directory


def get_stages_directory(experiment=None, pass_name=None):
    """Resolve the local stages root, optionally narrowed to an experiment pass."""
    if getenv('INSIDE_STAGE'):
        raise ValueError("Not available inside docker container")
    base_dir = get_repository_directory()
    experiment = experiment if experiment is not None else globals().get('EXPERIMENT')
    pass_name = pass_name or getenv('PASS')
    default_directory = join(base_dir, 'stages')
    experiment_directory = join(base_dir, experiment) if experiment else None
    if experiment_directory and isdir(experiment_directory):
        experiment_dirs = [experiment_directory]
    else:
        experiment_dirs = sorted(glob(join(base_dir, f'*stages*{experiment}*'))) if experiment else []
    if experiment and not experiment_dirs:
        raise ValueError(f"No stages directory found for experiment '{experiment}'")
    candidate_roots = experiment_dirs if experiment else [default_directory]

    if pass_name:
        pass_directories = [join(root, pass_name) for root in candidate_roots]
        existing = [directory for directory in pass_directories if isdir(directory)]
        if existing:
            return existing[0]
        if experiment:
            raise ValueError(f"No pass '{pass_name}' found for experiment '{experiment}'")

    if experiment_dirs:
        return experiment_dirs[0]
    return default_directory
