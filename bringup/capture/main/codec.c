#include "codec.h"

uint32_t capture_crc32(const void *data, size_t length)
{
    return capture_crc32_update(0, data, length);
}

uint32_t capture_crc32_update(uint32_t previous, const void *data, size_t length)
{
    const uint8_t *bytes = data;
    uint32_t crc = ~previous;
    for (size_t n = 0; n < length; ++n) {
        crc ^= bytes[n];
        for (unsigned bit = 0; bit < 8; ++bit)
            crc = (crc >> 1) ^ (UINT32_C(0xedb88320) & (0U - (crc & 1U)));
    }
    return ~crc;
}

void capture_base64(const uint8_t *data, size_t length, char *out)
{
    static const char alphabet[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    size_t dst = 0;
    for (size_t n = 0; n < length; n += 3) {
        uint32_t value = (uint32_t)data[n] << 16;
        if (n + 1 < length) value |= (uint32_t)data[n + 1] << 8;
        if (n + 2 < length) value |= data[n + 2];
        out[dst++] = alphabet[(value >> 18) & 63];
        out[dst++] = alphabet[(value >> 12) & 63];
        out[dst++] = n + 1 < length ? alphabet[(value >> 6) & 63] : '=';
        out[dst++] = n + 2 < length ? alphabet[value & 63] : '=';
    }
    out[dst] = '\0';
}
