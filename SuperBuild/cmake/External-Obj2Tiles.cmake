set(_proj_name obj2tiles)
set(_SB_BINARY_DIR "${SB_BINARY_DIR}/${_proj_name}")

set(OBJ2TILES_VERSION v1.13.1)
set(OBJ2TILES_EXT "")

set(OBJ2TILES_ARCH "Linux64")
set(OBJ2TILES_SHA256 "930328e7038abd6952358ef8aea218ba33bf15958d7b91aed1d668b112b5c007")
if (WIN32)
    set(OBJ2TILES_EXT ".exe")
    if(CMAKE_SYSTEM_PROCESSOR STREQUAL "ARM64" OR CMAKE_SYSTEM_PROCESSOR STREQUAL "arm64")
        set(OBJ2TILES_ARCH "WinArm64")
        set(OBJ2TILES_SHA256 "34ba4c0e5c6f581867f4632905514d36d68df512e0f40b1e4116d16d0c716ea5")
    else()
        set(OBJ2TILES_ARCH "Win64")
        set(OBJ2TILES_SHA256 "1d10a922c7eb6c1911242a4977fa619eb783967d373ebf7f9d8c36512113ab46")
    endif()
elseif(${CMAKE_SYSTEM_PROCESSOR} STREQUAL "aarch64")
    set(OBJ2TILES_ARCH "LinuxArm64")
    set(OBJ2TILES_SHA256 "84fb808bd48e758b871c9804fdef7c3b271ab954a1df314942f6c4558530f5eb")
elseif(APPLE)
    if(${CMAKE_SYSTEM_PROCESSOR} STREQUAL "arm64")
        set(OBJ2TILES_ARCH "OsxArm64")
        set(OBJ2TILES_SHA256 "2be965c8da096a2932f8e2e63ff45a8b1607b42e2505eeb72b0fc10b2ba5da1d")
    else()
        set(OBJ2TILES_ARCH "Osx64")
        set(OBJ2TILES_SHA256 "2ee96b6372a06f393124bfb44eee9db36c996bcea9291679961c46241c98b364")
    endif()
endif()


ExternalProject_Add(${_proj_name}
  PREFIX            ${_SB_BINARY_DIR}
  TMP_DIR           ${_SB_BINARY_DIR}/tmp
  STAMP_DIR         ${_SB_BINARY_DIR}/stamp
  #--Download step--------------
  DOWNLOAD_DIR      ${SB_DOWNLOAD_DIR}
  URL           https://github.com/OpenDroneMap/Obj2Tiles/releases/download/${OBJ2TILES_VERSION}/Obj2Tiles-${OBJ2TILES_ARCH}.zip
  URL_HASH      SHA256=${OBJ2TILES_SHA256}
  SOURCE_DIR        ${SB_SOURCE_DIR}/${_proj_name}
  UPDATE_COMMAND    ""
  CONFIGURE_COMMAND ""
  BUILD_IN_SOURCE 1
  BUILD_COMMAND     ""
  INSTALL_COMMAND  ${CMAKE_COMMAND} -E copy ${SB_SOURCE_DIR}/${_proj_name}/Obj2Tiles${OBJ2TILES_EXT} ${SB_INSTALL_DIR}/bin
  #--Output logging-------------
  LOG_DOWNLOAD      OFF
  LOG_CONFIGURE     OFF
  LOG_BUILD         OFF
)