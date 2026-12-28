cmake_minimum_required(VERSION 3.25)
project(hydroisomerization_v1 VERSION 0.1.0 LANGUAGES C Fortran)

option(HYDROISO_ENABLE_TESTS "Build V1 tests" ON)
option(HYDROISO_OPENMP "Parallelize the pellet RHS over radial cells" OFF)
find_package(SUNDIALS REQUIRED COMPONENTS cvode nvecserial sunmatrixdense sunlinsoldense
             sunmatrixband sunlinsolband)

set(HYDROISO_CORE_SOURCES
  Fortran-ComputingCore/kinds.f90
  Fortran-ComputingCore/constants.f90
  Fortran-ComputingCore/model_types.f90
  Fortran-ComputingCore/chemistry/species.f90
  Fortran-ComputingCore/chemistry/stoichiometry.f90
  Fortran-ComputingCore/chemistry/arrhenius.f90
  Fortran-ComputingCore/chemistry/kinetics.f90
  Fortran-ComputingCore/transport/film.f90
  Fortran-ComputingCore/transport/knudsen.f90
  Fortran-ComputingCore/transport/liquid_diffusion.f90
  Fortran-ComputingCore/numerics/fvm_1d.f90
  Fortran-ComputingCore/pellet/pellet_1d.f90
  Fortran-ComputingCore/pellet/effectiveness.f90
  Fortran-ComputingCore/io/config.f90
  Fortran-ComputingCore/io/output.f90
  Fortran-ComputingCore/io/cli.f90
)

add_library(hydroiso_core STATIC ${HYDROISO_CORE_SOURCES})
set_target_properties(hydroiso_core PROPERTIES
  Fortran_MODULE_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/modules"
)
target_compile_options(hydroiso_core PRIVATE
  $<$<COMPILE_LANGUAGE:Fortran>:-Wall;-Wextra;-Wimplicit-interface;-fcheck=all;-fbacktrace>
)

if(HYDROISO_OPENMP)
  find_package(OpenMP REQUIRED COMPONENTS Fortran)
  target_link_libraries(hydroiso_core PUBLIC OpenMP::OpenMP_Fortran)
endif()

add_library(hydroiso_cvode STATIC
  Fortran-ComputingCore/numerics/solver_api.f90
  Fortran-ComputingCore/numerics/cvode_backend.f90
)
set_target_properties(hydroiso_cvode PROPERTIES
  Fortran_MODULE_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/modules"
)
target_include_directories(hydroiso_cvode PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/modules")
target_link_libraries(hydroiso_cvode PUBLIC
  hydroiso_core
  SUNDIALS::fcvode_mod_shared
  SUNDIALS::fnvecserial_mod_shared
  SUNDIALS::fsunmatrixdense_mod_shared
  SUNDIALS::fsunlinsoldense_mod_shared
  SUNDIALS::fsunmatrixband_mod_shared
  SUNDIALS::fsunlinsolband_mod_shared
)

add_executable(hydroiso_v1 Fortran-ComputingCore/main.f90)
target_include_directories(hydroiso_v1 PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/modules")
target_link_libraries(hydroiso_v1 PRIVATE hydroiso_cvode)

if(HYDROISO_ENABLE_TESTS)
  enable_testing()
  add_executable(test_core tests/fortran/test_core.f90)
  target_include_directories(test_core PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/modules")
  target_link_libraries(test_core PRIVATE hydroiso_core)
  add_test(NAME core_formulas COMMAND test_core)
endif()
