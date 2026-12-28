program hydroiso_v1
  use, intrinsic :: iso_c_binding, only: c_double
  use kinds, only: dp, i8
  !$ use omp_lib, only: omp_get_num_threads
  use species, only: ns
  use model_types, only: simulation_config, solver_stats
  use cli, only: parse_arguments
  use output_io, only: write_constants, write_diagnostics
  use kinetics, only: kinetic_parameters, initialize_kinetics, reaction_rates
  use output_io, only: open_film_outputs, write_film_snapshot
  use pellet_1d, only: surface_concentrations
  use, intrinsic :: ieee_arithmetic, only: ieee_is_finite
  use stoichiometry, only: build_stoichiometric_matrix
  use knudsen, only: effective_knudsen_diffusivity
  use liquid_diffusion, only: effective_liquid_diffusivity
  use pellet_1d, only: initialize_pellet_model, pellet_mesh, volume_average_concentration, &
                       volume_average_rates, surface_fluxes, minimum_concentration, pellet_rhs
  use cvode_backend, only: cvode_solver, create_cvode_solver
  use output_io, only: output_files, open_outputs, write_snapshot, write_statistics, &
                       write_diffusivities, close_outputs
  implicit none

  type(simulation_config) :: cfg
  type(kinetic_parameters) :: kinetic_model
  type(cvode_solver) :: solver
  type(solver_stats) :: stats
  type(output_files) :: files
  character(len=:), allocatable :: output_directory, action
  real(dp) :: diffusivity(ns), average(ns), average_rates(ns), surface_rates(ns), flux(ns)
  real(dp) :: average_sources(ns), balance_residuals(ns), average_rhs(ns)
  real(dp) :: derivative_average(ns), nu(ns,ns)
  real(dp) :: current_time, target_time, cmin
  real(c_double), allocatable, target :: solution(:)
  real(c_double), pointer :: state(:), integral
  integer(i8) :: start_tick, stop_tick, tick_rate, solve_ticks
  real(dp), allocatable :: derivative_state(:)
  integer :: i, j, k, sample
  logical :: steady_converged, has_film
  real(dp) :: surface(ns), bulk_rates(ns), bi(ns)

  call parse_arguments(cfg, action, output_directory)
  kinetic_model = initialize_kinetics(cfg%temperature, cfg%ln_k0_forward, cfg%activation_forward, &
                                      cfg%ln_k0_reverse, cfg%activation_reverse, cfg%reversible, &
                                      cfg%acid_activity, cfg%concentration_reference)
  if (action == 'arrhenius') then
    call write_constants(kinetic_model)
    stop
  end if

  if (trim(cfg%run_mode) == 'demo') then
    write(*,'(a)') 'WARNING: RESULTS ARE NOT EXPERIMENTALLY VALIDATED'
  end if
  if (cfg%nr < 2) error stop 'radial_cells must be at least 2.'
  if (cfg%radius <= 0.0_dp) error stop 'pellet radius must be positive.'
  if (cfg%tortuosity <= 0.0_dp) error stop 'tortuosity must be positive.'

  select case (trim(cfg%diffusion_model))
  case ('knudsen')
    do i = 1, ns
      diffusivity(i) = effective_knudsen_diffusivity(cfg%pore_radius, cfg%temperature, &
                                                     cfg%molar_mass(i), cfg%porosity, cfg%tortuosity)
    end do
  case ('liquid_molecular')
    do i = 1, ns
      diffusivity(i) = effective_liquid_diffusivity(cfg%bulk_diffusivity_reference(i), &
        cfg%diffusivity_reference_temperature, cfg%solvent_viscosity_reference, &
        cfg%temperature, cfg%solvent_viscosity, cfg%porosity, cfg%tortuosity)
    end do
  case default
    error stop 'Unsupported diffusion model in Fortran core.'
  end select
  if (action == 'diffusion') then
    call write_diffusivities(output_directory, diffusivity)
    stop
  end if
  has_film = cfg%model_version == 'V2.1'
  if (has_film) then
    if (any(diffusivity<=0).or..not.all(ieee_is_finite(diffusivity))) error stop 'Invalid diffusivity'
    bi = cfg%km*(cfg%radius/diffusivity)
    if (any(bi<=0).or..not.all(ieee_is_finite(bi))) error stop 'Invalid mass transfer Biot number'
    call initialize_pellet_model(cfg%nr, cfg%radius, diffusivity, cfg%c_bulk, kinetic_model, film_km=cfg%km)
    call reaction_rates(cfg%c_bulk, kinetic_model, bulk_rates)
  else
    call initialize_pellet_model(cfg%nr, cfg%radius, diffusivity, cfg%c_bulk, kinetic_model)
  end if
  nu = build_stoichiometric_matrix()

  ! Keep the extra ODE out of the steady-state and nonnegativity tests.
  allocate(solution(ns*cfg%nr+1))
  state => solution(:ns*cfg%nr)
  integral => solution(size(solution))
  integral = 0.0_dp
  allocate(derivative_state(ns*cfg%nr))
  do j = 1, cfg%nr
    k = (j-1)*ns
    state(k+1:k+ns) = cfg%c_initial
  end do

  call open_outputs(trim(output_directory), files)
  if (has_film) call open_film_outputs(output_directory, files, cfg%km, bi, cfg%c_bulk)
  call write_diffusivities(trim(output_directory), diffusivity)
  call calculate_observables()
  call write_current_snapshot(cfg%t_start)
  solver = create_cvode_solver(solution, cfg)
  current_time = cfg%t_start
  steady_converged = .false.
  if (trim(cfg%simulation_mode) == 'steady') then
    cfg%t_end = cfg%steady_maximum_time
  end if
  solve_ticks = 0_i8
  sample = 1
  target_time = min(cfg%t_start + cfg%output_interval, cfg%t_end)
  do while (current_time < cfg%t_end - 10.0_dp*epsilon(cfg%t_end))
    if (cfg%benchmark) call system_clock(start_tick, tick_rate)
    call solver%advance(target_time, current_time)
    if (cfg%benchmark) then
      call system_clock(stop_tick)
      solve_ticks = solve_ticks + stop_tick - start_tick
    end if
    call validate_nonnegative(current_time)
    call calculate_observables()
    call write_current_snapshot(current_time)
    if (trim(cfg%simulation_mode) == 'steady') then
      if (maxval(abs(derivative_state)) < cfg%steady_tolerance) then
        steady_converged = .true.
        exit
      end if
    end if
    sample = sample + 1
    target_time = min(cfg%t_start + sample*cfg%output_interval, cfg%t_end)
    if (cfg%t_end-target_time < 8*spacing(cfg%t_end)) target_time = cfg%t_end
    if (target_time <= current_time .and. current_time < cfg%t_end) error stop 'Time increment too small'
  end do
  call solver%statistics(stats)
  cmin = minimum_concentration(state)
  call write_statistics(trim(output_directory), stats, cmin)
  call solver%finalize()
  call close_outputs(files)
  if (cfg%benchmark) call report_benchmark()
  if (action == 'simulate') call write_diagnostics(output_directory)
  write(*,'(a,i0)') 'CVODE steps: ', stats%steps
  write(*,'(a,es12.4)') 'Minimum concentration: ', cmin
  if (trim(cfg%simulation_mode) == 'steady') then
    write(*,'(a,l1)') 'Steady state converged: ', steady_converged
    if (.not. steady_converged) error stop 'Steady-state tolerance was not reached.'
  end if
  write(*,'(a)') trim(cfg%model_version)//' calculation completed.'
contains
  subroutine write_current_snapshot(time)
    real(dp), intent(in) :: time
    real(dp) :: consumed
    consumed = integral
    if (cfg%band_solver .and. time > cfg%t_start) then
      ! Cylindrical material balance: chemical sink = net inflow - change in inventory.
      consumed = integral + (cfg%c_initial(1) - average(1))
    end if
    call write_snapshot(files, time, pellet_mesh, state, average, average_rates, surface_rates, flux, &
                        average_sources, balance_residuals, consumed)
    if (has_film) then
      call surface_concentrations(state,surface)
      call write_film_snapshot(files,time,surface,-flux/cfg%km,average_rates,bulk_rates)
    end if
  end subroutine write_current_snapshot

  subroutine report_benchmark()
    integer :: threads, repeats, iter
    integer(i8) :: t0, t1
    real(dp) :: sink
    threads = 0
    !$omp parallel
    !$omp single
    !$ threads = omp_get_num_threads()
    !$omp end single
    !$omp end parallel
    ! Time just the cell loop on the final state, separately from CVODE and CSV.
    repeats = max(64, 250000/cfg%nr)
    call system_clock(t0)
    do iter = 1, repeats
      if (cfg%band_solver) then
        call pellet_rhs(state, derivative_state)
      else
        call pellet_rhs(state, derivative_state, sink)
      end if
    end do
    call system_clock(t1)
    write(*,'(a,i0)') 'omp_threads=', threads
    write(*,'(a,f16.9)') 'solve_s=', real(solve_ticks,dp)/real(tick_rate,dp)
    write(*,'(a,f16.6)') 'rhs_us=', 1.0e6_dp*real(t1-t0,dp)/real(tick_rate,dp)/repeats
  end subroutine report_benchmark

  subroutine calculate_observables()
    call volume_average_concentration(state, average)
    call volume_average_rates(state, average_rates, surface_rates)
    call surface_fluxes(state, flux)
    average_sources = matmul(nu, average_rates)
    average_rhs = average_sources - (2.0_dp/cfg%radius)*flux
    call pellet_rhs(state, derivative_state)
    call volume_average_concentration(derivative_state, derivative_average)
    balance_residuals = derivative_average-average_rhs
  end subroutine calculate_observables

  subroutine validate_nonnegative(time)
    real(dp), intent(in) :: time
    real(dp) :: minimum_value
    minimum_value = minimum_concentration(state)
    if (minimum_value < -cfg%negative_error) then
      write(*,'(a,es12.4,a,es12.4)') 'ERROR: concentration ', minimum_value, ' at time ', time
      error stop 'Substantial negative concentration; no clamping applied.'
    else if (minimum_value < -cfg%negative_warning) then
      write(*,'(a,es12.4,a,es12.4)') 'WARNING: small negative concentration ', minimum_value, ' at time ', time
    end if
  end subroutine validate_nonnegative
end program hydroiso_v1
