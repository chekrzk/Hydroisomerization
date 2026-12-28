module cli
  use kinds, only: dp
  use model_types, only: simulation_config
  use config_io, only: read_simulation_config
  use, intrinsic :: ieee_arithmetic, only: ieee_is_finite
  use, intrinsic :: iso_fortran_env, only: error_unit
  implicit none
  private
  public :: parse_arguments
contains
  function argument(i) result(value)
    integer, intent(in) :: i
    character(:), allocatable :: value
    integer :: n
    call get_command_argument(i,length=n)
    if (n==0) call fail('Empty argument')
    allocate(character(n)::value)
    call get_command_argument(i,value)
  end function

  subroutine fail(message)
    character(*), intent(in) :: message
    write(error_unit,'(a)') message
    error stop 2
  end subroutine

  function number(s) result(x)
    character(*), intent(in) :: s
    real(dp) :: x
    integer :: ios
    if (verify(s,'0123456789+-.eEdD')/=0) call fail('Invalid number: '//s)
    read(s,*,iostat=ios) x
    if (ios/=0) call fail('Invalid number: '//s)
    if (.not.ieee_is_finite(x)) call fail('Non-finite value')
  end function

  subroutine parse_arguments(cfg,action,out)
    type(simulation_config),intent(out) :: cfg
    character(:),allocatable,intent(out) :: action,out
    character(:),allocatable :: path,key,value
    integer :: i,n,ios
    n=command_argument_count()
    if (n<1) call fail('Use --help for usage')
    action=argument(1)
    out=''
    path=''
    select case(action)
    case('--help','-h')
      print '(a)', 'hydroiso_v1 simulate --config case.nml --output DIR [options]', &
        '  --radius-mm N --porosity N --tortuosity N --radial-cells N --t-end N --output-interval N --max-step N', &
        '  --linear-solver dense|band (default dense) --benchmark on|off (default off)', &
        '  --model V1|V2.1 --km N (uniform film coefficient in m/s for V2.1)', &
        'hydroiso_v1 arrhenius --config case.nml --temperature-c N', &
        'hydroiso_v1 diffusion --config case.nml --output DIR [--porosity N --tortuosity N]', &
        'Legacy: hydroiso_v1 case.nml DIR. DIR must already exist.'
      stop
    case('simulate','diffusion','arrhenius')
      if (mod(n,2)==0) call fail('Missing flag value')
      do i=2,n,2
        key=argument(i)
        if (key=='--config') then
          if (len(path)>0) call fail('Duplicate --config')
          path=argument(i+1)
        else if (key=='--output') then
          if (len(out)>0) call fail('Duplicate --output')
          out=argument(i+1)
        end if
      end do
      if (len(path)==0) call fail('Missing --config')
      if (action/='arrhenius'.and.len(out)==0) call fail('Missing --output')
      call read_simulation_config(path,cfg)
      do i=2,n,2
        key=argument(i)
        value=argument(i+1)
        if (key=='--config') cycle
        if (action=='arrhenius') then
          if (key/='--temperature-c') call fail('Unknown arrhenius option: '//key)
          cfg%temperature=number(value)+273.15_dp
          cycle
        end if
        select case(key)
        case('--output')
          cycle
        case('--porosity')
          cfg%porosity=number(value)
        case('--tortuosity')
          cfg%tortuosity=number(value)
        case default
          if (action/='simulate') call fail('Unknown diffusion option: '//key)
          select case(key)
          case('--linear-solver')
            if (value/='dense'.and.value/='band') call fail('Expected dense or band')
            cfg%band_solver=value=='band'
          case('--benchmark')
            if (value/='on'.and.value/='off') call fail('Expected on or off')
            cfg%benchmark=value=='on'
          case('--model')
            if (value/='V1'.and.value/='V2.1') call fail('Expected V1 or V2.1')
            cfg%model_version=value
          case('--km')
            cfg%km=number(value)
            if (cfg%km(1)<=0) call fail('Expected positive km')
          case('--radius-mm')
            cfg%radius=number(value)/1000.0_dp
          case('--radial-cells')
            if (verify(value,'0123456789')/=0) call fail('Expected integer cell count')
            read(value,*,iostat=ios) cfg%nr
            if (ios/=0) call fail('Invalid cell count')
          case('--t-end')
            cfg%t_end=number(value)
          case('--output-interval')
            cfg%output_interval=number(value)
          case('--max-step')
            cfg%max_step=number(value)
          case default
            call fail('Unknown simulate option: '//key)
          end select
        end select
      end do
    case default
      if (n/=2.or.index(action,'-')==1) call fail('Unknown command. Use --help')
      out=argument(2)
      call read_simulation_config(action,cfg)
      action='legacy'
    end select
    select case(cfg%model_version)
    case('V1')
      if (.not.all(abs(cfg%km)<=0.0_dp)) call fail('Film coefficients require V2.1')
    case('V2.1')
      if (.not.all(ieee_is_finite(cfg%km)).or.any(cfg%km<=0)) call fail('Expected 15 finite positive km values')
    case default
      call fail('Unknown model version')
    end select
    if (.not.(cfg%temperature>0.and.ieee_is_finite(cfg%temperature))) call fail('Invalid temperature')
    if (action=='arrhenius') return
    if (.not.(cfg%porosity>0.and.cfg%porosity<1.and.cfg%tortuosity>0)) call fail('Invalid pore structure')
    if (.not.(cfg%output_interval>0.and.cfg%t_end>cfg%t_start.and.cfg%max_step>0)) call fail('Invalid time settings')
    if (cfg%t_start+cfg%output_interval<=cfg%t_start) call fail('Time interval too small')
  end subroutine
end module cli
