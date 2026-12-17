find_package(Protobuf REQUIRED)
include_directories(${Protobuf_INCLUDE_DIRS})
link_libraries(${Protobuf_LIBRARIES})

find_package(PkgConfig REQUIRED)
pkg_check_modules(GRPC REQUIRED IMPORTED_TARGET GLOBAL grpc++)

link_libraries(protobuf::libprotobuf PkgConfig::GRPC)

set(source_files
    model/OpenCDAClient.cc
    proto/carla.grpc.pb.cc
    proto/carla.pb.cc
)

set(header_files
    model/OpenCDAClient.h
    proto/carla.grpc.pb.h
    proto/carla.pb.h
)

set(test_sources
    # Add test sources if any
)

build_lib(
  LIBNAME carla
  SOURCE_FILES ${source_files}
  HEADER_FILES ${header_files}
  LIBRARIES_TO_LINK
    ${protobuf}
    ${libcore}
    ${libmobility}
    ${libinternet}
  TEST_SOURCES ${test_sources}
)

