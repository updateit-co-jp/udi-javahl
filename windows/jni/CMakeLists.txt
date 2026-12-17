# Builds libsvnjavahl-1.dll. Subversion 1.15's CMake build does not cover JavaHL yet
# (see "TODO: Also add SVN_ENABLE_JAVAHL" in its CMakeLists.txt), so the JNI sources are
# compiled here against the libsvn_* import libraries produced by Subversion's own CMake build.
cmake_minimum_required(VERSION 3.20)
project(svnjavahl CXX C)
set(SVN_SRC "" CACHE PATH "Subversion source tree")
set(SVN_OUT "" CACHE PATH "Subversion CMake build tree")
set(JNI_HEADERS_DIR "" CACHE PATH "javac -h output")
find_package(JNI REQUIRED)
# vcpkg's toolchain puts its installed tree on the search path.
find_path(APR_INCLUDE_DIR apr.h REQUIRED)
find_library(APR_LIBRARY NAMES libapr-1 apr-1 REQUIRED)
file(GLOB_RECURSE JAVAHL_SRC "${SVN_SRC}/subversion/bindings/javahl/native/*.cpp")
add_library(svnjavahl SHARED ${JAVAHL_SRC})
set_target_properties(svnjavahl PROPERTIES OUTPUT_NAME libsvnjavahl-1 PREFIX "")
target_include_directories(svnjavahl PRIVATE
    ${JNI_INCLUDE_DIRS} ${JNI_HEADERS_DIR}
    "${SVN_SRC}/subversion/include" "${SVN_SRC}/subversion" "${SVN_OUT}" "${SVN_OUT}/subversion"
    "${SVN_SRC}/subversion/bindings/javahl/native" ${APR_INCLUDE_DIR})
target_compile_definitions(svnjavahl PRIVATE WIN32 _WINDOWS APR_DECLARE_STATIC=0)
file(GLOB_RECURSE SVN_LIBS "${SVN_OUT}/*libsvn_*.lib")
target_link_libraries(svnjavahl PRIVATE ${SVN_LIBS} ${APR_LIBRARY})
