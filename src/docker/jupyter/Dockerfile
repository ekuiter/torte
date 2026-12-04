FROM quay.io/jupyter/scipy-notebook:2025-03-14

USER root
COPY requirements.txt /tmp/evaluation-requirements.txt
# store playwright's browser outside the build user's home so notebook kernels can use it
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/chromium
# tell kaleido where to find the browser for pdf and png exports
ENV BROWSER_PATH=/usr/local/bin/chromium
# playwright installs native chromium and its system libraries on amd64 and arm64
# --no-shell skips the additional headless-shell download; kaleido uses the full browser
# link the versioned browser executable to the stable path configured above
RUN pip install --no-cache-dir -r /tmp/evaluation-requirements.txt \
    && playwright install --with-deps --no-shell chromium \
    && ln -s "$(python -c 'from playwright.sync_api import sync_playwright; print(sync_playwright().start().chromium.executable_path)')" "$BROWSER_PATH" \
    && apt-get install -y --no-install-recommends fonts-linuxlibertine \
    && rm -rf /var/lib/apt/lists/*

USER ${NB_UID}
WORKDIR /home
