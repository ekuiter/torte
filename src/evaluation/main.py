from pathlib import Path

def load_evaluation(namespace):
    """Load shared helpers into a notebook's namespace."""
    directory = Path(__file__).resolve().parent
    namespace['_eval_directory'] = directory
    for module in ['imports', 'stage', 'data', 'plot', 'stats', 'features', 'configurability', 'scalability']:
        exec((directory / f'{module}.py').read_text(encoding='utf-8'), namespace)
