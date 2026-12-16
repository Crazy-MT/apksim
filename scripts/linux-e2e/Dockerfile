ARG BASE=ghcr.io/aglose/apksim@sha256:eee1c7927b26d4746f8ac247b56d5616050d37e9a1bc5d07f5c2796017d8204f
FROM ${BASE} AS engine
FROM engine AS browser
USER root
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/browsers
RUN sed -i 's|http://|https://|g;s/^Components:.*/Components: main/' /etc/apt/sources.list.d/ubuntu.sources && \
    apt-get -o Acquire::Retries=3 update && apt-get -o Acquire::Retries=3 install -y --no-install-recommends \
    libnss3 libatk-bridge2.0-0t64 libcups2t64 libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 \
    libxrandr2 libgbm1 libasound2t64 libpango-1.0-0 libcairo2 libdrm2 fonts-liberation && rm -rf /var/lib/apt/lists/*
FROM engine AS packages
USER root
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/browsers
RUN python3 -c 'import urllib.request; urllib.request.urlretrieve("https://files.pythonhosted.org/packages/44/3c/d717024885424591d5376220b5e836c2d5293ce2011523c9de23ff7bf068/pip-25.3-py3-none-any.whl","/tmp/pip.whl")' && \
    echo '9655943313a94722b7774661c21049070f6bbb0a1516bf02f7c8d5d9201514cd  /tmp/pip.whl' | sha256sum -c - && \
    PYTHONPATH=/tmp/pip.whl python3 -m pip install --no-cache-dir --target /opt/e2e-lib playwright==1.56.0 Pillow==12.2.0 && rm /tmp/pip.whl
ENV PYTHONPATH=/opt/e2e-lib
RUN PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT=120000 python3 -m playwright install chromium --only-shell

FROM engine AS java
WORKDIR /src
ADD --checksum=sha256:29f6d3918ee02db4400c103bc25dd90a22491c3a395867d9393070cb96a7dd29 https://repo.maven.apache.org/maven2/org/eclipse/jdt/ecj/3.42.0/ecj-3.42.0.jar /tmp/ecj.jar
COPY runtime/src/main runtime/src/main
COPY runtime/stubs runtime/stubs
COPY scripts/linux-e2e/compile.sh .
RUN bash compile.sh

FROM ghcr.io/cirruslabs/flutter@sha256:8792ef0a357d99645620ea104accfa81b3780970418e116284be163e159b4c1f AS native
WORKDIR /src
COPY native native
RUN J="$(dirname "$(dirname "$(readlink -f "$(command -v javac)")")")" && \
    gcc -O2 -shared -fPIC -D_GNU_SOURCE -I"$J/include" -I"$J/include/linux" \
      -o /tmp/libelfloader.so native/elfloader.c native/linux/bionic_linux.c \
      native/linux/jnibridge_linux.c native/jnigraphics.c native/assets.c native/alooper.c -ldl -lpthread

FROM native AS fixture
COPY scripts/linux-e2e/fixture /fixture
COPY testapks/launch-priority/launch-priority.apk /fixture/base.apk
RUN bash /fixture/build.sh

FROM browser AS linux-e2e
COPY --from=packages /opt/e2e-lib /opt/e2e-lib
COPY --from=packages /opt/browsers /opt/browsers
ENV PYTHONPATH=/opt/e2e-lib APKSIM_NOCACHE=1 GALLIUM_DRIVER=softpipe LIBGL_ALWAYS_SOFTWARE=1 ANDROID_ROOT=/system HOME=/home/ubuntu
COPY --from=java /tmp/apksim.jar /opt/apksim/work/apksim.jar
COPY --from=native /tmp/libelfloader.so /opt/apksim/work/runtime/libelfloader.so
RUN mkdir -p /system/etc/security /reports /input && \
    ln -s /opt/apksim/work/runtime/fonts /system/fonts && ln -s /system/fonts/fonts.xml /system/etc/fonts.xml && \
    ln -s /etc/ssl/certs /system/etc/security/cacerts && \
    chown -R ubuntu:ubuntu /reports /work /opt/apksim/work/cache /opt/apksim/work/tmp && chown ubuntu /opt/apksim/work
COPY --from=fixture /tmp/probe.apk /input/app.apk
COPY scripts/linux-e2e/examples/selftest.json /input/plan.json
COPY scripts/linux-e2e/*.py /opt/e2e/
USER ubuntu
WORKDIR /work
ENTRYPOINT ["python3", "/opt/e2e/run.py"]
