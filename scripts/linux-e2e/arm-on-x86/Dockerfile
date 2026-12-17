# The host runs Python and Chromium natively. Only the guest JVM uses QEMU.
ARG RUNNER=apksim-e2e:local
FROM --platform=linux/arm64 ghcr.io/aglose/apksim@sha256:eee1c7927b26d4746f8ac247b56d5616050d37e9a1bc5d07f5c2796017d8204f AS arm
FROM ${RUNNER} AS build
USER root
RUN sed -i 's|http://|https://|g;s/^Components:.*/Components: main universe/' /etc/apt/sources.list.d/ubuntu.sources && \
    apt-get -o Acquire::Retries=2 update && \
    apt-get install -y --no-install-recommends qemu-user-static gcc-aarch64-linux-gnu libc6-dev-arm64-cross && \
    apt-get download openjdk-21-jdk-headless && \
    dpkg-deb -x openjdk*.deb /tmp/jdk
COPY native /src/native
WORKDIR /src
RUN J=/tmp/jdk/usr/lib/jvm/java-21-openjdk-amd64 && \
    aarch64-linux-gnu-gcc -O2 -shared -fPIC -D_GNU_SOURCE -I"$J/include" -I"$J/include/linux" \
      -o /tmp/libelfloader.so native/elfloader.c native/linux/bionic_linux.c native/linux/jnibridge_linux.c native/jnigraphics.c native/assets.c native/alooper.c -ldl -lpthread
FROM ${RUNNER}
COPY --from=build /usr/bin/qemu-aarch64-static /usr/bin/
USER root
RUN ln -s aarch64-linux-gnu/ld-linux-aarch64.so.1 /lib/ld-linux-aarch64.so.1
USER ubuntu
COPY --from=arm /usr/lib/aarch64-linux-gnu/ /usr/lib/aarch64-linux-gnu/
COPY --from=arm /opt/java/ /opt/java/
COPY --from=arm /opt/apksim/work/runtime/ /opt/apksim/work/runtime/
COPY --from=build /tmp/libelfloader.so /opt/apksim/work/runtime/libelfloader.so
COPY scripts/linux-e2e/arm-on-x86/java-arm /usr/local/bin/
COPY scripts/linux-e2e/run.py /opt/e2e/
ENV APKSIM_JAVA=/usr/local/bin/java-arm
RUN /usr/local/bin/java-arm -version
