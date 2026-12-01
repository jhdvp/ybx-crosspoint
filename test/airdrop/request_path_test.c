#include <assert.h>
#include <stdio.h>

#include "../../vendor/esp32drop/src/airdrop/core/ad_serve.h"

int main(void) {
  assert(http_reqline_is("POST /Discover HTTP/1.1", "POST /Discover"));
  assert(http_reqline_is("POST /Ask?x=1 HTTP/1.1", "POST /Ask"));
  assert(http_reqline_is("POST /Upload HTTP/1.1", "POST /Upload"));
  assert(!http_reqline_is("POST /AskMe HTTP/1.1", "POST /Ask"));
  assert(!http_reqline_is("POST /UploadX HTTP/1.1", "POST /Upload"));
  assert(!http_reqline_is("POST /Upload/../Books/x HTTP/1.1", "POST /Upload"));
  assert(!http_reqline_is("POST /DiscoverMore HTTP/1.1", "POST /Discover"));
  puts("AirDrop request path matching passed");
  return 0;
}
