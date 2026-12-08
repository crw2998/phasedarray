cmake_minimum_required(VERSION 3.16)
# Build only this app and its dependency closure; no RF or SD components needed.
set(COMPONENTS main)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(array_capture_bringup VERSION 0.1.0)
