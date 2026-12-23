// Local, read-only bridge for the newer LibRaw DLL. No sidecars or output files.
#include "libraw/libraw.h"
#include <cstdio>
#include <cstring>
#include <cwchar>
#include <fcntl.h>
#include <io.h>
#include <vector>

static int failed(const char *step, int code) {
    std::fprintf(stderr, "%s: %s (%d)\n", step, LibRaw::strerror(code), code);
    return 2;
}

static int render(LibRaw &raw, bool test) {
    auto &params = raw.imgdata.params;
    params.half_size = 1;
    params.use_camera_wb = test ? 0 : 1;
    params.no_auto_bright = 1;
    params.output_bps = 8;
    params.output_color = 1;
    int code = raw.unpack();
    if (code) return failed("unpack", code);
    const float r = raw.imgdata.color.cam_mul[0];
    const float g = raw.imgdata.color.cam_mul[1];
    const float b = raw.imgdata.color.cam_mul[2];
    code = raw.dcraw_process();
    if (code) return failed("process", code);
    libraw_processed_image_t *image = raw.dcraw_make_mem_image(&code);
    if (!image) return failed("image", code);
    const size_t size = size_t(image->width) * image->height * 3;
    bool ok = image->type == LIBRAW_IMAGE_BITMAP && image->colors == 3 &&
              image->bits == 8 && size > 0 && size == image->data_size &&
              size <= 192 * 1024 * 1024;
    if (ok) {
        _setmode(_fileno(stdout), _O_BINARY);
        std::printf("LRAW1 %u %u %.9g %.9g %.9g\n",
                    unsigned(image->width), unsigned(image->height), r, g, b);
        ok = std::fwrite(image->data, 1, size, stdout) == size && std::fflush(stdout) == 0;
    }
    LibRaw::dcraw_clear_mem(image);
    if (!ok) std::fprintf(stderr, "Invalid RGB image or output failed\n");
    return ok ? 0 : 3;
}

int wmain(int argc, wchar_t **argv) {
    if (argc != 2) return 1;
    LibRaw raw;
    if (std::wcscmp(argv[1], L"--selftest") == 0) {
        bool sony = false;
        for (int i = 0; i < LibRaw::cameraCount(); ++i) {
            const char *name = LibRaw::cameraList()[i];
            if (name && std::strstr(name, "ILCE-7M5")) sony = true;
        }
        if (!sony) return 4;
        // A tiny synthetic sensor image: tests unpack and RGB output, not a camera sample.
        std::vector<unsigned short> pixels(128 * 128);
        for (size_t i = 0; i < pixels.size(); ++i) pixels[i] = 1024 + (i % 128) * 400;
        int code = raw.open_bayer(reinterpret_cast<const unsigned char *>(pixels.data()),
            unsigned(pixels.size() * sizeof(unsigned short)), 128, 128,
            0, 0, 0, 0, 0, LIBRAW_OPENBAYER_RGGB, 0, 0, 0);
        if (code) return failed("open_bayer", code);
        return render(raw, true);
    }
    // Use the wide-character API for Korean and drive/network paths.
    int code = raw.open_file(argv[1]);
    if (code) return failed("open", code);
    return render(raw, false);
}
